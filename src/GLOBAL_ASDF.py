import json
import os
import base64
import copy
import time
import hashlib
from typing import Dict, List, Any, Union, Optional

# --- OPTIONAL: REAL AES ENCRYPTION (COMPATIBLE WITH PHP) ---
try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import padding
    HAS_AES = True
except ImportError:
    HAS_AES = False
    print("Warning: 'cryptography' module not found. Installing it (pip install cryptography) is required to read PHP ASDF files.")

# --- CROSS-PLATFORM FILE LOCKING ---
lock_impl = None
unlock_impl = None

if os.name == 'nt':  # Windows
    try:
        import msvcrt
        def _windows_lock(f, exclusive=False):
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 2147483647)
        def _windows_unlock(f):
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 2147483647)
        lock_impl = _windows_lock
        unlock_impl = _windows_unlock
    except ImportError:
        pass
else:  # Unix / Linux / MacOS
    try:
        import fcntl
        def _unix_lock(f, exclusive=False):
            op = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(f.fileno(), op)
        def _unix_unlock(f):
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        lock_impl = _unix_lock
        unlock_impl = _unix_unlock
    except ImportError:
        pass

if lock_impl is None:
    lock_impl = lambda f, e=False: None
    unlock_impl = lambda f: None


class ASDFPy:
    def __init__(self):
        self.file_path: str = ""
        self.password: str = ""
        self.data: Dict = {}
        self.indices: Dict = {}
        self.is_connected: bool = False
        self.in_transaction: bool = False
        self.transaction_backup: Union[Dict, None] = None
        self.key_size = 32

    # --- CRYPTO ENGINE ---
    def _crypto(self, data_str: str, key: str, action: str) -> str:
        # 1. Prepare Key (SHA-256 Hash to match PHP)
        key_hash = hashlib.sha256(key.encode('utf-8')).digest()

        if HAS_AES:
            # --- REAL AES-256-CBC (PHP COMPATIBLE) ---
            if action == 'encrypt':
                iv = os.urandom(16)
                cipher = Cipher(algorithms.AES(key_hash), modes.CBC(iv), backend=default_backend())
                encryptor = cipher.encryptor()
                
                # PKCS7 Padding
                padder = padding.PKCS7(128).padder()
                padded_data = padder.update(data_str.encode('utf-8')) + padder.finalize()
                
                ciphertext = encryptor.update(padded_data) + encryptor.finalize()
                return base64.b64encode(iv + ciphertext).decode('utf-8')
            else:
                try:
                    raw = base64.b64decode(data_str)
                    if len(raw) < 16: return "{}"
                    iv = raw[:16]
                    ciphertext = raw[16:]
                    
                    cipher = Cipher(algorithms.AES(key_hash), modes.CBC(iv), backend=default_backend())
                    decryptor = cipher.decryptor()
                    padded_data = decryptor.update(ciphertext) + decryptor.finalize()
                    
                    # PKCS7 Unpadding
                    unpadder = padding.PKCS7(128).unpadder()
                    data = unpadder.update(padded_data) + unpadder.finalize()
                    return data.decode('utf-8')
                except Exception as e:
                    print(f"Decryption Error: {e}")
                    return "{}"
        else:
            # --- FALLBACK BASE64 (NOT SECURE, NOT PHP COMPATIBLE) ---
            if action == 'encrypt':
                 return base64.b64encode(data_str.encode('utf-8')).decode('utf-8')
            else:
                 try:
                    return base64.b64decode(data_str).decode('utf-8')
                 except:
                    return "{}"

    # --- 1. CONNECTION & CREATION ---

    def create(self, table_name: str, password: str, columns: Union[List[str], Dict[str, str]] = [], description: str = "") -> bool:
        file_path = f"{table_name}.asdf"
        if os.path.exists(file_path):
            raise FileExistsError(f"ASDFPy Error: File '{file_path}' already exists.")

        col_defs = [{'name': 'id', 'type': 'number'}] 

        if isinstance(columns, dict):
            for name, type_ in columns.items():
                col_defs.append({'name': name, 'type': type_})
        else:
            for name in columns:
                col_defs.append({'name': name, 'type': 'text'})

        self.data = {
            'meta': {
                'name': table_name,
                'desc': description,
                'created_at': time.strftime("%Y-%m-%d %H:%M:%S"),
                'pk': 0,
                'indexed_cols': ['id']
            },
            'col_defs': col_defs,
            'rows': []
        }

        self.file_path = file_path
        self.password = password
        self.is_connected = True
        self._save(force=True)
        self._rebuild_indices()
        return True

    def connect(self, file_path: str, password: str) -> bool:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"ASDFPy Error: File '{file_path}' not found.")
        
        self.file_path = file_path
        self.password = password
        
        with open(file_path, 'r') as f:
            lock_impl(f, exclusive=False)
            try:
                raw_content = f.read()
            finally:
                unlock_impl(f)
        
        if not raw_content:
            raise ValueError("ASDFPy Error: File is empty.")
        
        decoded_json = self._crypto(raw_content, password, 'decrypt')
        try:
            self.data = json.loads(decoded_json)
        except json.JSONDecodeError:
             raise ValueError("ASDFPy Error: Invalid structure. Password incorrect or 'cryptography' lib missing for PHP file.")
        
        if not self.data or 'meta' not in self.data:
            raise ValueError("ASDFPy Error: Invalid structure. Decryption failed.")
            
        self.is_connected = True
        self._rebuild_indices()
        return True

    # --- 2. CORE CRUD OPERATIONS ---

    def insert_row(self, data_array: Dict[str, Any]) -> int:
        if 'meta' in self.data and 'pk' in self.data['meta']:
            self.data['meta']['pk'] += 1
            auto_id = self.data['meta']['pk']
        else:
            auto_id = 0
            
        new_row = []
        for col in self.data.get('col_defs', []):
            col_name = col['name']
            if col_name == 'id':
                new_row.append(auto_id)
                continue
            val = data_array.get(col_name, "")
            if col.get('type') == 'boolean':
                if str(val).lower() in ['true', '1', 'on']: val = '1'
                else: val = '0'
            new_row.append(val)
        
        self.data['rows'].append(new_row)
        self._save()
        self._rebuild_indices()
        return auto_id

    def insert_column(self, col_name: str, type_: str = 'text', default_value: Any = "") -> bool:
        if self._get_column_index(col_name) != -1: return False
        self.data['col_defs'].append({'name': col_name, 'type': type_})
        if type_ == 'boolean' and default_value == "": default_value = "0"
        for row in self.data['rows']: row.append(default_value)
        self._save()
        return True

    def update(self, conditions: Dict[str, Any], updates: Dict[str, Any]) -> int:
        count = 0
        col_map = {name: i for i, name in enumerate(self.get_column_names())}
        for col in list(conditions.keys()) + list(updates.keys()):
            if col not in col_map: return 0

        for row in self.data['rows']:
            match = True
            for col, val in conditions.items():
                idx = col_map[col]
                if str(row[idx]) != str(val):
                    match = False
                    break
            if match:
                for col, new_val in updates.items():
                    row[col_map[col]] = new_val
                count += 1
        
        if count > 0:
            self._save()
            self._rebuild_indices()
        return count

    def update_cell(self, row_index: int, col_name: str, new_value: Any) -> bool:
        col_idx = self._get_column_index(col_name)
        if col_idx == -1 or row_index < 0 or row_index >= len(self.data['rows']): return False
        self.data['rows'][row_index][col_idx] = new_value
        self._save()
        self._rebuild_indices()
        return True

    def delete(self, conditions: Dict[str, Any]) -> int:
        if not conditions: return 0
        col_map = {name: i for i, name in enumerate(self.get_column_names())}
        initial_count = len(self.data['rows'])
        new_rows = []
        for row in self.data['rows']:
            match = True
            for col, val in conditions.items():
                idx = col_map.get(col, -1)
                if idx == -1 or str(row[idx]) != str(val): match = False; break
            if not match: new_rows.append(row)
        
        deleted_count = initial_count - len(new_rows)
        if deleted_count > 0:
            self.data['rows'] = new_rows
            self._save()
            self._rebuild_indices()
        return deleted_count

    def truncate(self) -> bool:
        self.data['rows'] = []
        self._save()
        self._rebuild_indices()
        return True

    def drop(self) -> bool:
        if os.path.exists(self.file_path):
            os.remove(self.file_path)
            self.is_connected = False
            self.data = {}
            return True
        return False

    # --- 3. RETRIEVAL METHODS ---

    def find(self, conditions: Dict[str, Any] = {}) -> List[Dict[str, Any]]:
        all_data = self.get_data()
        if not conditions: return all_data
        results = []
        for row in all_data:
            match = True
            for col, val in conditions.items():
                if str(row.get(col)) != str(val): match = False; break
            if match: results.append(row)
        return results

    def find_one_fast(self, col_name: str, value: Any) -> Union[Dict[str, Any], None]:
        if col_name in self.indices and value in self.indices[col_name]:
            row_idx = self.indices[col_name][value][0]
            return self._row_to_dict(self.data['rows'][row_idx])
        return self._find_linear_one(col_name, value)

    def find_range(self, col_name: str, operator: str, value: Any) -> List[Dict[str, Any]]:
        if col_name not in self.indices: return self._find_linear_range(col_name, operator, value)
        results = []
        for key, row_indices in self.indices[col_name].items():
            match = False
            try: k, v = float(key), float(value)
            except: k, v = str(key), str(value)

            if operator == '>': match = k > v
            elif operator == '>=': match = k >= v
            elif operator == '<': match = k < v
            elif operator == '<=': match = k <= v
            elif operator == '=': match = k == v
            
            if (operator in ['<', '<=']) and k > v: break
            if (operator in ['>', '>=']) and k < v: continue
            
            if match:
                for idx in row_indices: results.append(self._row_to_dict(self.data['rows'][idx]))
        return results

    def exists(self, col_name: str, value: Any) -> bool:
        if col_name in self.indices: return value in self.indices[col_name]
        return self._find_linear_one(col_name, value) is not None

    def get_cell(self, row_index: int, col_name: str) -> Any:
        idx = self._get_column_index(col_name)
        if idx == -1 or row_index < 0 or row_index >= len(self.data['rows']): return None
        return self.data['rows'][row_index][idx]

    def get_column_data(self, col_name: str) -> List[Any]:
        idx = self._get_column_index(col_name)
        if idx == -1: return []
        return [row[idx] for row in self.data['rows']]

    def get_data(self) -> List[Dict[str, Any]]:
        return [self._row_to_dict(row) for row in self.data.get('rows', [])]

    def get_column_names(self) -> List[str]:
        return [col['name'] for col in self.data.get('col_defs', [])]

    # --- 4. ADVANCED FEATURES ---

    def add_index(self, col_name: str) -> bool:
        if col_name not in self.get_column_names(): return False
        if 'indexed_cols' not in self.data['meta']: self.data['meta']['indexed_cols'] = []
        if col_name not in self.data['meta']['indexed_cols']:
            self.data['meta']['indexed_cols'].append(col_name)
            self._save()
            self._rebuild_indices()
        return True

    def join(self, foreign_db: 'ASDFPy', local_col: str, foreign_col: str, join_type: str = 'INNER') -> List[Dict[str, Any]]:
        if not self.is_connected: return []
        local_data = self.get_data()
        foreign_data = foreign_db.get_data()
        foreign_name = foreign_db.data['meta']['name']
        foreign_map = {}
        for f_row in foreign_data:
            key = f_row.get(foreign_col)
            if key is not None:
                if key not in foreign_map: foreign_map[key] = []
                foreign_map[key].append(f_row)
        
        results = []
        for l_row in local_data:
            key = l_row.get(local_col)
            matches = foreign_map.get(key, [])
            if not matches:
                if join_type == 'LEFT': results.append(l_row)
            else:
                for match in matches:
                    merged = l_row.copy()
                    for fk, fv in match.items(): merged[f"{foreign_name}.{fk}"] = fv
                    results.append(merged)
        return results

    # --- 5. TRANSACTION (ACID) ---

    def begin_transaction(self) -> bool:
        if self.in_transaction: return False
        self.in_transaction = True
        self.transaction_backup = copy.deepcopy(self.data)
        return True

    def commit(self) -> bool:
        if not self.in_transaction: return False
        self.in_transaction = False
        self.transaction_backup = None
        self._save(force=True)
        return True

    def rollback(self) -> bool:
        if not self.in_transaction: return False
        if self.transaction_backup is not None:
            self.data = self.transaction_backup
            self._rebuild_indices()
        self.in_transaction = False
        self.transaction_backup = None
        return True

    # --- 6. UTILS & HELPERS ---

    def upload(self, file_path: str) -> str:
        if os.path.exists(file_path):
            with open(file_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode('utf-8')
                mime = "application/octet-stream"
                if file_path.endswith('.png'): mime = "image/png"
                elif file_path.endswith('.jpg'): mime = "image/jpeg"
                return f"data:{mime};base64,{encoded}"
        return ""

    def export_json(self, include_meta: bool = True) -> str:
        if include_meta: return json.dumps(self.data)
        return json.dumps(self.get_data())

    def import_json(self, json_string: str) -> bool:
        try:
            arr = json.loads(json_string)
            if isinstance(arr, list):
                for row_obj in arr: self.insert_row(row_obj)
                return True
        except: pass
        return False

    def get_html_table(self, table_style: str = "", header_style: str = "", cell_style: str = "") -> str:
        if not self.is_connected: return "<p>Error: Not connected.</p>"
        cols = self.get_column_names()
        rows = self.get_data()
        html = f"<table style='{table_style}'><thead><tr>"
        for col in cols: html += f"<th style='{header_style}'>{col.capitalize()}</th>"
        html += "</tr></thead><tbody>"
        for row in rows:
            html += "<tr>"
            for col in cols:
                val = str(row.get(col, ""))
                display = val
                if val.startswith("data:image"): display = f"<img src='{val}' style='max-height:50px;'>"
                elif val.startswith("http"): display = f"<a href='{val}'>Link</a>"
                html += f"<td style='{cell_style}'>{display}</td>"
            html += "</tr>"
        html += "</tbody></table>"
        return html

    def change_column_type(self, col_name: str, new_type: str) -> bool:
        for col in self.data.get('col_defs', []):
            if col['name'] == col_name:
                col['type'] = new_type
                self._save()
                return True
        return False

    # --- INTERNAL HELPERS ---

    def _save(self, force: bool = False) -> None:
        if not self.is_connected: return
        if self.in_transaction and not force: return
        
        json_data = json.dumps(self.data)
        encoded_data = self._crypto(json_data, self.password, 'encrypt')
        
        with open(self.file_path, 'w') as f:
            lock_impl(f, exclusive=True)
            try:
                f.seek(0)
                f.truncate()
                f.write(encoded_data)
            finally:
                unlock_impl(f)

    def _rebuild_indices(self):
        self.indices = {}
        indexed_cols = self.data.get('meta', {}).get('indexed_cols', ['id'])
        col_names = self.get_column_names()
        for col_name in indexed_cols:
            if col_name not in col_names: continue
            col_idx = col_names.index(col_name)
            self.indices[col_name] = {}
            for r_idx, row in enumerate(self.data['rows']):
                val = row[col_idx]
                if val not in self.indices[col_name]: self.indices[col_name][val] = []
                self.indices[col_name][val].append(r_idx)
            try:
                sorted_keys = sorted(self.indices[col_name].keys(), key=lambda x: (float(x) if str(x).replace('.','',1).isdigit() else str(x)))
                self.indices[col_name] = {k: self.indices[col_name][k] for k in sorted_keys}
            except: pass

    def _get_column_index(self, name: str) -> int:
        for i, col in enumerate(self.data.get('col_defs', [])):
            if col['name'] == name: return i
        return -1

    def _row_to_dict(self, row: List[Any]) -> Dict[str, Any]:
        cols = self.get_column_names()
        return {col: (row[i] if i < len(row) else None) for i, col in enumerate(cols)}

    def _find_linear_one(self, col_name: str, value: Any) -> Optional[Dict[str, Any]]:
        idx = self._get_column_index(col_name)
        if idx == -1: return None
        for row in self.data['rows']:
            if str(row[idx]) == str(value): return self._row_to_dict(row)
        return None

    def _find_linear_range(self, col_name: str, operator: str, value: Any) -> List[Dict[str, Any]]:
        idx = self._get_column_index(col_name)
        if idx == -1: return []
        results = []
        for row in self.data['rows']:
            val = row[idx]
            match = False
            try: a, b = float(val), float(value)
            except: a, b = str(val), str(value)
            if operator == '>': match = a > b
            elif operator == '>=': match = a >= b
            elif operator == '<': match = a < b
            elif operator == '<=': match = a <= b
            elif operator == '=': match = a == b
            if match: results.append(self._row_to_dict(row))
        return results
