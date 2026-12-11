# **ASDF Python**
Website: https://acrobite.in/asdf/
Guide: https://acrobite.in/asdf/guide/

A complete, high-performance Python implementation of the Acrobite Structured Data File (ASDF) system. Fully compatible with PHP ASDF files.

Developed By: Sarthak Sharma (Founder & CEO, Acrobite)

## **📦 Installation**

1. **Extract** the zip file.  
2. **Install** dependencies:  
   pip install \-r requirements.txt

   *(The cryptography library is required for AES-256 compatibility with PHP)*

## **🚀 Usage**

### **Initialize & Create**

from src.asdfpy import ASDFPy

db \= ASDFPy()

\# Create a new database  
db.create('Users', 'secure\_key', {  
    'name': 'text',  
    'email': 'email',  
    'active': 'boolean'  
})

### **Insert & Fetch**

\# Connect  
db.connect('Users.asdf', 'secure\_key')

\# Insert  
new\_id \= db.insert\_row({  
    'name': 'Python User',  
    'email': 'py@asdf.io',  
    'active': True  
})

\# Find  
user \= db.find\_one\_fast('email', 'py@asdf.io')  
print(user)

## **🔐 Compatibility**

This library uses **AES-256-CBC** encryption, making it 100% compatible with files created by the PHP ASDF engine and the ASDM Dashboard.
