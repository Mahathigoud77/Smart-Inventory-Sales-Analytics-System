# Smart Inventory & Sales Analytics System

A Flask + SQLite web application for product inventory, sales recording, low-stock monitoring and sales reporting.

## Features
- Admin login and logout
- Dashboard with product count, stock units, low-stock count, sales count and revenue
- Product CRUD (create, read, update, delete) with unique SKU validation
- Search products by name, SKU or category; filter low-stock products
- Sales recording with stock validation and automatic stock deduction
- Prevents sales with insufficient stock or invalid quantities
- Sales history, top-selling/revenue products and daily sales report
- JSON summary endpoint at `/api/summary`
- Responsive Bootstrap interface

## Requirements
- Python 3.10 or newer
- Internet connection for Bootstrap CDN on first page load (the app itself runs locally)

## Setup (Windows PowerShell)
```powershell
cd smart_inventory_sales_analytics
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000

## Default login
- Username: `admin`
- Password: `Admin@123`

Change the default password and `SECRET_KEY` before any real deployment. This is a local demonstration project, not production-hardened software.

## Database
SQLite database `inventory.db` is created automatically on first run. To use another file:
```powershell
$env:DATABASE_PATH = "C:\path\to\inventory.db"
```

## Run tests
```powershell
python -m unittest discover -s tests -v
```

## Notes
- Currency display uses INR (₹).
- Sales history is retained; products with sales history cannot be deleted to preserve reports.
- Sales are committed transactionally so stock is deducted only when a valid sale is recorded.
- MySQL is not configured in this version; SQLite is the implemented database.
