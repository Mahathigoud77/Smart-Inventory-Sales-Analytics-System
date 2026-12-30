import os
import sqlite3
from datetime import date, datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, g, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "inventory.db"))

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-secret-key"),
        DATABASE=DATABASE,
        TESTING=False,
    )
    if test_config:
        app.config.update(test_config)

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db():
        db = get_db()
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            price REAL NOT NULL CHECK(price >= 0),
            quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity >= 0),
            reorder_level INTEGER NOT NULL DEFAULT 5 CHECK(reorder_level >= 0),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            unit_price REAL NOT NULL CHECK(unit_price >= 0),
            total REAL NOT NULL CHECK(total >= 0),
            customer TEXT NOT NULL DEFAULT 'Walk-in',
            sold_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)
        user = db.execute("SELECT id FROM users WHERE username='admin'").fetchone()
        if not user:
            db.execute("INSERT INTO users(username,password_hash) VALUES(?,?)",
                       ("admin", generate_password_hash("Admin@123")))
        db.commit()

    @app.before_request
    def ensure_database():
        init_db()

    def login_required(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            return fn(*args, **kwargs)
        return wrapped

    @app.route("/")
    def home():
        return redirect(url_for("dashboard") if session.get("user_id") else url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                return redirect(url_for("dashboard"))
            flash("Invalid username or password.", "danger")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        stats = {
            "products": db.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            "units": db.execute("SELECT COALESCE(SUM(quantity),0) FROM products").fetchone()[0],
            "low": db.execute("SELECT COUNT(*) FROM products WHERE quantity <= reorder_level").fetchone()[0],
            "sales_count": db.execute("SELECT COUNT(*) FROM sales").fetchone()[0],
            "revenue": db.execute("SELECT COALESCE(SUM(total),0) FROM sales").fetchone()[0],
        }
        low_stock = db.execute("SELECT * FROM products WHERE quantity <= reorder_level ORDER BY quantity, name LIMIT 8").fetchall()
        recent = db.execute("""SELECT s.*, p.name product_name, p.sku FROM sales s
                               JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 8""").fetchall()
        monthly = db.execute("""SELECT substr(sold_at,1,7) month, ROUND(SUM(total),2) revenue
                                FROM sales GROUP BY substr(sold_at,1,7) ORDER BY month DESC LIMIT 6""").fetchall()
        return render_template("dashboard.html", stats=stats, low_stock=low_stock, recent=recent, monthly=list(reversed(monthly)))

    @app.route("/products", methods=["GET", "POST"])
    @login_required
    def products():
        db = get_db()
        if request.method == "POST":
            try:
                sku = request.form["sku"].strip().upper()
                name = request.form["name"].strip()
                category = request.form.get("category", "").strip()
                price = float(request.form["price"])
                quantity = int(request.form["quantity"])
                reorder = int(request.form.get("reorder_level", 5))
                if not sku or not name or price < 0 or quantity < 0 or reorder < 0:
                    raise ValueError
                db.execute("""INSERT INTO products(sku,name,category,price,quantity,reorder_level)
                              VALUES(?,?,?,?,?,?)""", (sku,name,category,price,quantity,reorder))
                db.commit()
                flash("Product added successfully.", "success")
            except sqlite3.IntegrityError:
                flash("SKU already exists. Use a unique SKU.", "danger")
            except (ValueError, KeyError):
                flash("Enter valid product details. Price and stock cannot be negative.", "danger")
            return redirect(url_for("products"))
        q = request.args.get("q", "").strip()
        status = request.args.get("status", "")
        sql = "SELECT * FROM products WHERE (name LIKE ? OR sku LIKE ? OR category LIKE ?)"
        params = [f"%{q}%", f"%{q}%", f"%{q}%"]
        if status == "low":
            sql += " AND quantity <= reorder_level"
        elif status == "available":
            sql += " AND quantity > reorder_level"
        sql += " ORDER BY name"
        rows = db.execute(sql, params).fetchall()
        return render_template("products.html", products=rows, q=q, status=status)

    @app.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_product(product_id):
        db = get_db()
        product = db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if not product:
            flash("Product not found.", "danger")
            return redirect(url_for("products"))
        if request.method == "POST":
            try:
                name = request.form["name"].strip()
                category = request.form.get("category", "").strip()
                price = float(request.form["price"])
                quantity = int(request.form["quantity"])
                reorder = int(request.form.get("reorder_level", 5))
                if not name or price < 0 or quantity < 0 or reorder < 0:
                    raise ValueError
                db.execute("""UPDATE products SET name=?,category=?,price=?,quantity=?,reorder_level=?
                              WHERE id=?""", (name,category,price,quantity,reorder,product_id))
                db.commit()
                flash("Product updated.", "success")
                return redirect(url_for("products"))
            except (ValueError, KeyError):
                flash("Please enter valid values.", "danger")
        return render_template("edit_product.html", product=product)

    @app.route("/products/<int:product_id>/delete", methods=["POST"])
    @login_required
    def delete_product(product_id):
        db = get_db()
        if db.execute("SELECT 1 FROM sales WHERE product_id=?", (product_id,)).fetchone():
            flash("Cannot delete a product with sales history. Keep the record for reporting.", "danger")
        else:
            db.execute("DELETE FROM products WHERE id=?", (product_id,))
            db.commit()
            flash("Product deleted.", "success")
        return redirect(url_for("products"))

    @app.route("/sales", methods=["GET", "POST"])
    @login_required
    def sales():
        db = get_db()
        if request.method == "POST":
            try:
                product_id = int(request.form["product_id"])
                quantity = int(request.form["quantity"])
                customer = request.form.get("customer", "Walk-in").strip() or "Walk-in"
                if quantity <= 0:
                    raise ValueError
                db.execute("BEGIN IMMEDIATE")
                product = db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
                if not product:
                    raise ValueError
                if product["quantity"] < quantity:
                    db.rollback()
                    flash(f"Insufficient stock. Only {product['quantity']} unit(s) available.", "danger")
                    return redirect(url_for("sales"))
                total = round(product["price"] * quantity, 2)
                db.execute("INSERT INTO sales(product_id,quantity,unit_price,total,customer) VALUES(?,?,?,?,?)",
                           (product_id,quantity,product["price"],total,customer))
                db.execute("UPDATE products SET quantity=quantity-? WHERE id=?", (quantity,product_id))
                db.commit()
                flash(f"Sale recorded. Total: ₹{total:.2f}", "success")
            except (ValueError, KeyError):
                db.rollback()
                flash("Choose a product and enter a positive quantity.", "danger")
            return redirect(url_for("sales"))
        products = db.execute("SELECT * FROM products WHERE quantity > 0 ORDER BY name").fetchall()
        history = db.execute("""SELECT s.*,p.name product_name,p.sku FROM sales s
                                JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 100""").fetchall()
        return render_template("sales.html", products=products, sales=history)

    @app.route("/reports")
    @login_required
    def reports():
        db = get_db()
        top = db.execute("""SELECT p.name,p.sku, SUM(s.quantity) units, ROUND(SUM(s.total),2) revenue
                            FROM sales s JOIN products p ON p.id=s.product_id
                            GROUP BY p.id ORDER BY revenue DESC LIMIT 10""").fetchall()
        daily = db.execute("""SELECT date(sold_at) day, ROUND(SUM(total),2) revenue, SUM(quantity) units
                              FROM sales GROUP BY date(sold_at) ORDER BY day DESC LIMIT 30""").fetchall()
        return render_template("reports.html", top=top, daily=daily)

    @app.route("/api/summary")
    @login_required
    def api_summary():
        db = get_db()
        return jsonify({
            "product_count": db.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            "stock_units": db.execute("SELECT COALESCE(SUM(quantity),0) FROM products").fetchone()[0],
            "sales_revenue": round(db.execute("SELECT COALESCE(SUM(total),0) FROM sales").fetchone()[0],2)
        })

    return app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
