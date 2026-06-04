from src.GLOBAL_ASDF import ASDFPy
import os

print("--- ASDF Python Demo ---")

db = ASDFPy()
DB_NAME = "PythonDemo"
PASS = "secret123"

# 1. Cleanup old test
if os.path.exists(f"{DB_NAME}.asdf"):
    os.remove(f"{DB_NAME}.asdf")

# 2. Create
print(f"Creating {DB_NAME}.asdf...")
db.create(DB_NAME, PASS, {'username': 'text', 'score': 'number'})

# 3. Insert
print("Inserting rows...")
db.insert_row({'username': 'Alice', 'score': 100})
db.insert_row({'username': 'Bob', 'score': 50})
db.insert_row({'username': 'Charlie', 'score': 75})

# 4. Find Range (Score > 60)
print("\nSearching for scores > 60:")
winners = db.find_range('score', '>', 60)
for w in winners:
    print(f"- {w['username']} ({w['score']})")

print("\nDemo Complete.")