import os
import tempfile
import unittest
from app import create_app

class InventoryAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(delete=False)
        self.tmp.close()
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-secret", "DATABASE": self.tmp.name})
        self.client = self.app.test_client()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def login(self):
        return self.client.post("/login", data={"username":"admin","password":"Admin@123"}, follow_redirects=True)

    def add_product(self, sku="SKU-1", name="Test Laptop", price="100", qty="10", reorder="2"):
        return self.client.post("/products", data={"sku":sku,"name":name,"category":"Electronics",
            "price":price,"quantity":qty,"reorder_level":reorder}, follow_redirects=True)

    def test_login_required(self):
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)

    def test_login_and_dashboard(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Dashboard", response.data)

    def test_add_search_and_edit_product(self):
        self.login()
        response = self.add_product()
        self.assertIn(b"Test Laptop", response.data)
        response = self.client.get("/products?q=SKU-1")
        self.assertIn(b"Test Laptop", response.data)
        with self.app.test_request_context():
            pass
        with self.client:
            self.client.get("/products")
            # Product id is 1 in this fresh test database.
            response = self.client.post("/products/1/edit", data={"name":"Updated Laptop",
                "category":"IT","price":"120","quantity":"8","reorder_level":"3"}, follow_redirects=True)
            self.assertIn(b"Updated Laptop", response.data)

    def test_sale_reduces_stock_and_calculates_revenue(self):
        self.login()
        self.add_product()
        response = self.client.post("/sales", data={"product_id":"1","quantity":"3","customer":"Asha"}, follow_redirects=True)
        self.assertIn(b"Sale recorded", response.data)
        with self.app.app_context():
            from flask import g
            import sqlite3
            db = sqlite3.connect(self.tmp.name)
            self.assertEqual(db.execute("SELECT quantity FROM products WHERE id=1").fetchone()[0], 7)
            self.assertAlmostEqual(db.execute("SELECT total FROM sales WHERE id=1").fetchone()[0], 300.0)
            db.close()

    def test_insufficient_stock_rejected(self):
        self.login()
        self.add_product(qty="2")
        response = self.client.post("/sales", data={"product_id":"1","quantity":"3"}, follow_redirects=True)
        self.assertIn(b"Insufficient stock", response.data)
        import sqlite3
        db = sqlite3.connect(self.tmp.name)
        self.assertEqual(db.execute("SELECT quantity FROM products WHERE id=1").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 0)
        db.close()

    def test_duplicate_sku_rejected(self):
        self.login()
        self.add_product()
        response = self.add_product(name="Second laptop")
        self.assertIn(b"SKU already exists", response.data)

    def test_api_summary(self):
        self.login()
        self.add_product()
        response = self.client.get("/api/summary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["product_count"], 1)
        self.assertEqual(response.get_json()["stock_units"], 10)

    def test_delete_product_without_sales(self):
        self.login()
        self.add_product()
        response = self.client.post("/products/1/delete", follow_redirects=True)
        self.assertIn(b"No products found", response.data)

if __name__ == "__main__":
    unittest.main()
