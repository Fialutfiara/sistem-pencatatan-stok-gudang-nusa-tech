import os
import secrets
import hmac
from datetime import date, datetime

from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash
from sqlalchemy import func

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["ADMIN_USERNAME"] = os.environ.get("ADMIN_USERNAME", "")
app.config["ADMIN_PASSWORD_HASH"] = os.environ.get("ADMIN_PASSWORD_HASH", "")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///nusa_tech.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.environ.get("RENDER_EXTERNAL_HOSTNAME"))
SYSTEM_USERNAME = "_system"

os.makedirs(app.instance_path, exist_ok=True)

db = SQLAlchemy(app)
csrf = CSRFProtect(app)


@app.before_request
def require_login():
    if request.endpoint in {"login", "health", "static", None}:
        return
    if not app.config["ADMIN_USERNAME"] or not app.config["ADMIN_PASSWORD_HASH"]:
        return render_template("login.html", setup_required=True), 503
    if not session.get("authenticated"):
        return redirect(url_for("login"))


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

class Category(db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    products = db.relationship("Product", backref="category", lazy=True)


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    current_stock = db.Column(db.Integer, nullable=False, default=0)
    transactions = db.relationship("StockTransaction", backref="product", lazy=True)


class StockTransaction(db.Model):
    __tablename__ = "stock_transactions"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    type = db.Column(db.String(10), nullable=False)  # masuk atau keluar
    quantity = db.Column(db.Integer, nullable=False)
    transaction_date = db.Column(db.Date, nullable=False, default=date.today)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


def parse_positive_int(value):
    try:
        number = int(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def get_system_user_id():
    system_user = User.query.filter_by(username=SYSTEM_USERNAME).first()
    if system_user is None:
        system_user = User(
            username=SYSTEM_USERNAME,
            password_hash=generate_password_hash(secrets.token_urlsafe(48)),
        )
        db.session.add(system_user)
        db.session.flush()
    return system_user.id


@app.cli.command("init-db")
def init_db():
    """Buat tabel, akun internal pencatat transaksi, dan kategori awal."""
    db.create_all()
    get_system_user_id()

    default_categories = ["Perangkat Elektronik", "Aksesori Komputer"]
    for name in default_categories:
        if not Category.query.filter_by(name=name).first():
            db.session.add(Category(name=name))
    db.session.commit()
    print("Database siap.")


@app.route("/")
def index():
    return redirect(url_for("dashboard"))


@app.route("/health")
def health():
    return "ok", 200


@app.route("/login", methods=["GET", "POST"])
def login():
    if not app.config["ADMIN_USERNAME"] or not app.config["ADMIN_PASSWORD_HASH"]:
        return render_template("login.html", setup_required=True), 503
    if session.get("authenticated"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if (
            hmac.compare_digest(username, app.config["ADMIN_USERNAME"])
            and check_password_hash(app.config["ADMIN_PASSWORD_HASH"], password)
        ):
            session.clear()
            session["authenticated"] = True
            return redirect(url_for("dashboard"))
        flash("Username atau kata sandi tidak valid.", "danger")
    return render_template("login.html", setup_required=False)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    product_count = Product.query.count()
    total_stock = db.session.query(func.coalesce(func.sum(Product.current_stock), 0)).scalar()
    incoming = db.session.query(func.coalesce(func.sum(StockTransaction.quantity), 0)).filter_by(type="masuk").scalar()
    outgoing = db.session.query(func.coalesce(func.sum(StockTransaction.quantity), 0)).filter_by(type="keluar").scalar()
    recent = StockTransaction.query.order_by(
        StockTransaction.transaction_date.desc(), StockTransaction.id.desc()
    ).limit(8).all()
    return render_template(
        "dashboard.html", product_count=product_count, total_stock=total_stock,
        incoming=incoming, outgoing=outgoing, recent=recent
    )


@app.route("/categories")
def categories():
    all_categories = Category.query.order_by(Category.name).all()
    return render_template("categories.html", categories=all_categories)


@app.route("/categories/<int:category_id>")
def category_detail(category_id):
    category = db.get_or_404(Category, category_id)
    products = Product.query.filter_by(category_id=category.id).order_by(Product.name).all()
    return render_template("category_detail.html", category=category, products=products)


@app.route("/products")
def products():
    all_products = Product.query.order_by(Product.name).all()
    return render_template("products.html", products=all_products)


@app.route("/products/add", methods=["GET", "POST"])
def product_add():
    all_categories = Category.query.order_by(Category.name).all()
    if not all_categories:
        flash("Buat kategori terlebih dahulu.", "warning")
        return redirect(url_for("categories"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category_id = parse_positive_int(request.form.get("category_id"))
        opening_stock_raw = request.form.get("opening_stock", "0")
        try:
            opening_stock = int(opening_stock_raw)
            if opening_stock < 0:
                raise ValueError
        except (TypeError, ValueError):
            opening_stock = None

        category = db.session.get(Category, category_id) if category_id else None
        if not name or not category or opening_stock is None:
            flash("Isi nama, kategori, dan stok awal dengan benar. Stok awal tidak boleh negatif.", "danger")
            return render_template("product_form.html", categories=all_categories, product=None)
        product = Product(name=name, category_id=category.id, current_stock=opening_stock)
        db.session.add(product)
        db.session.flush()
        if opening_stock > 0:
            db.session.add(StockTransaction(
                product_id=product.id, user_id=get_system_user_id(), type="masuk",
                quantity=opening_stock, transaction_date=date.today(),
                notes="Stok awal saat produk dibuat"
            ))
        db.session.commit()
        flash("Produk berhasil ditambahkan.", "success")
        return redirect(url_for("category_detail", category_id=category.id))
    return render_template("product_form.html", categories=all_categories, product=None)


@app.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
def product_edit(product_id):
    product = db.get_or_404(Product, product_id)
    all_categories = Category.query.order_by(Category.name).all()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category_id = parse_positive_int(request.form.get("category_id"))
        category = db.session.get(Category, category_id) if category_id else None
        if not name or not category:
            flash("Nama produk dan kategori wajib diisi.", "danger")
        else:
            product.name = name
            product.category_id = category.id
            db.session.commit()
            flash("Data produk berhasil diperbarui.", "success")
            return redirect(url_for("category_detail", category_id=category.id))
    return render_template("product_form.html", categories=all_categories, product=product)


@app.route("/transactions/add", methods=["GET", "POST"])
def transaction_add():
    all_products = Product.query.order_by(Product.name).all()
    if not all_products:
        flash("Tambahkan produk terlebih dahulu sebelum mencatat transaksi.", "warning")
        return redirect(url_for("product_add"))
    if request.method == "POST":
        product_id = parse_positive_int(request.form.get("product_id"))
        quantity = parse_positive_int(request.form.get("quantity"))
        transaction_type = request.form.get("type")
        date_raw = request.form.get("transaction_date", "")
        notes = request.form.get("notes", "").strip()
        product = db.session.get(Product, product_id) if product_id else None
        try:
            transaction_date = datetime.strptime(date_raw, "%Y-%m-%d").date()
        except ValueError:
            transaction_date = None

        if not product or not quantity or transaction_type not in ("masuk", "keluar") or not transaction_date:
            flash("Periksa kembali produk, jenis transaksi, jumlah, dan tanggal.", "danger")
            return render_template("transaction_form.html", products=all_products, today=date.today().isoformat())
        if transaction_type == "keluar" and quantity > product.current_stock:
            flash(f"Stok {product.name} hanya {product.current_stock} unit. Barang keluar melebihi stok.", "danger")
            return render_template("transaction_form.html", products=all_products, today=date.today().isoformat())

        # Simpan transaksi dan ubah stok dalam satu transaksi database.
        if transaction_type == "masuk":
            product.current_stock += quantity
        else:
            product.current_stock -= quantity
        db.session.add(StockTransaction(
            product_id=product.id, user_id=get_system_user_id(), type=transaction_type,
            quantity=quantity, transaction_date=transaction_date, notes=notes or None
        ))
        db.session.commit()
        flash("Transaksi tersimpan dan stok berhasil diperbarui.", "success")
        return redirect(url_for("history"))
    return render_template("transaction_form.html", products=all_products, today=date.today().isoformat())


@app.route("/history")
def history():
    query = StockTransaction.query.join(Product).order_by(
        StockTransaction.transaction_date.desc(), StockTransaction.id.desc()
    )
    product_id = request.args.get("product_id", type=int)
    type_filter = request.args.get("type", "")
    start_date = request.args.get("start_date", "")
    end_date = request.args.get("end_date", "")
    if product_id:
        query = query.filter(StockTransaction.product_id == product_id)
    if type_filter in ("masuk", "keluar"):
        query = query.filter(StockTransaction.type == type_filter)
    try:
        if start_date:
            query = query.filter(StockTransaction.transaction_date >= datetime.strptime(start_date, "%Y-%m-%d").date())
        if end_date:
            query = query.filter(StockTransaction.transaction_date <= datetime.strptime(end_date, "%Y-%m-%d").date())
    except ValueError:
        flash("Format tanggal filter tidak valid.", "warning")
    transactions = query.all()
    all_products = Product.query.order_by(Product.name).all()
    return render_template(
        "history.html", transactions=transactions, products=all_products,
        selected_product=product_id, selected_type=type_filter,
        start_date=start_date, end_date=end_date
    )


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)
