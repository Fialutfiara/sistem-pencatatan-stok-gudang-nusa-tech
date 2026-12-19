import csv
import io
import os
import secrets
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import (
    Flask, abort, flash, g, make_response, redirect, render_template, request,
    session, url_for,
)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import func, inspect, text
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["ADMIN_USERNAME"] = os.environ.get("ADMIN_USERNAME", "")
app.config["ADMIN_PASSWORD_HASH"] = os.environ.get("ADMIN_PASSWORD_HASH", "")
app.config["OWNER_USERNAME"] = os.environ.get("OWNER_USERNAME", "")
app.config["OWNER_PASSWORD_HASH"] = os.environ.get("OWNER_PASSWORD_HASH", "")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "INVENTORY_TEST_DATABASE_URI", "sqlite:///nusa_tech.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    bool(os.environ.get("RENDER_EXTERNAL_HOSTNAME"))
    or os.environ.get("SESSION_COOKIE_SECURE", "").strip().lower() in {"1", "true", "yes"}
)
ROLE_NAMES = {"petugas": "Petugas", "kepala": "Kepala", "owner": "Owner"}
SYSTEM_USERNAME = "_system"

os.makedirs(app.instance_path, exist_ok=True)

db = SQLAlchemy(app)
csrf = CSRFProtect(app)


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="petugas")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    auth_version = db.Column(db.Integer, nullable=False, default=1)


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
    minimum_stock = db.Column(db.Integer, nullable=False, default=5)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    transactions = db.relationship("StockTransaction", backref="product", lazy=True)


class StockTransaction(db.Model):
    __tablename__ = "stock_transactions"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    type = db.Column(db.String(10), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    transaction_date = db.Column(db.Date, nullable=False, default=date.today)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    cancelled_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    cancel_reason = db.Column(db.String(255), nullable=True)
    user = db.relationship("User", foreign_keys=[user_id])
    cancelled_by = db.relationship("User", foreign_keys=[cancelled_by_id])


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"
    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    details = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    actor = db.relationship("User")


@app.before_request
def load_current_user():
    g.current_user = db.session.get(User, session.get("user_id")) if session.get("user_id") else None
    if g.current_user is not None and not g.current_user.is_active:
        session.clear()
        g.current_user = None
    elif g.current_user is not None and session.get("auth_version") != g.current_user.auth_version:
        session.clear()
        g.current_user = None

    if request.endpoint in {"login", "health", "static", None}:
        return
    if g.current_user is None:
        return redirect(url_for("login", next=request.full_path))
    if g.current_user.must_change_password and request.endpoint != "change_password":
        return redirect(url_for("change_password"))


@app.context_processor
def inject_user():
    return {"current_user": getattr(g, "current_user", None), "role_names": ROLE_NAMES}


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = getattr(g, "current_user", None)
            if user is None:
                return redirect(url_for("login"))
            if user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def log_activity(action, details):
    actor = getattr(g, "current_user", None)
    db.session.add(ActivityLog(
        actor_id=actor.id if actor else None,
        action=action,
        details=details[:500],
    ))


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
            role="petugas",
            is_active=False,
        )
        db.session.add(system_user)
        db.session.flush()
    else:
        system_user.is_active = False
    return system_user.id


def upgrade_schema():
    additions = {
        "users": {
            "role": "VARCHAR(20) NOT NULL DEFAULT 'petugas'",
            "is_active": "BOOLEAN NOT NULL DEFAULT 1",
            "must_change_password": "BOOLEAN NOT NULL DEFAULT 0",
            "auth_version": "INTEGER NOT NULL DEFAULT 1",
        },
        "products": {
            "minimum_stock": "INTEGER NOT NULL DEFAULT 5",
            "is_active": "BOOLEAN NOT NULL DEFAULT 1",
        },
        "stock_transactions": {
            "cancelled_at": "DATETIME",
            "cancelled_by_id": "INTEGER REFERENCES users(id)",
            "cancel_reason": "VARCHAR(255)",
        },
    }
    inspector = inspect(db.engine)
    for table, columns in additions.items():
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, definition in columns.items():
            if name not in existing:
                db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
    db.session.commit()


def seed_configured_accounts():
    configured = [
        (app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD_HASH"], "kepala"),
        (app.config["OWNER_USERNAME"], app.config["OWNER_PASSWORD_HASH"], "owner"),
    ]
    usernames = [username for username, password_hash, _ in configured if username or password_hash]
    if len(usernames) != len(set(usernames)) or SYSTEM_USERNAME in usernames:
        raise RuntimeError("Username akun awal harus berbeda dan bukan username internal.")
    for username, password_hash, role in configured:
        if not username and not password_hash:
            continue
        if not username or not password_hash:
            raise RuntimeError(f"Username dan password hash untuk akun {role} harus diatur bersama.")
        try:
            check_password_hash(password_hash, "")
        except (TypeError, ValueError) as error:
            raise RuntimeError(f"Password hash untuk akun {role} tidak valid.") from error
        if not User.query.filter_by(username=username).first():
            db.session.add(User(username=username, password_hash=password_hash, role=role))
            log_activity("account.bootstrap", f"Akun role {ROLE_NAMES[role]} dibuat dari konfigurasi.")
        elif User.query.filter_by(username=username).first().role != role:
            raise RuntimeError(f"Username akun konfigurasi {username} sudah digunakan untuk role lain.")
    db.session.commit()


@app.cli.command("init-db")
def init_db():
    """Create missing tables and safely add role-related columns to existing SQLite databases."""
    db.create_all()
    upgrade_schema()
    get_system_user_id()
    default_categories = ["Perangkat Elektronik", "Aksesori Komputer"]
    for name in default_categories:
        if not Category.query.filter_by(name=name).first():
            db.session.add(Category(name=name))
    db.session.commit()
    seed_configured_accounts()
    print("Database siap. Atur ADMIN_USERNAME/ADMIN_PASSWORD_HASH untuk akun Kepala awal.")


@app.cli.command("create-user")
def create_user():
    """Create a user interactively without passing a plaintext password on the command line."""
    import getpass

    username = input("Username: ").strip()
    role = input("Role (petugas/kepala/owner): ").strip().lower()
    if not username or role not in ROLE_NAMES or username == SYSTEM_USERNAME:
        raise RuntimeError("Username atau role tidak valid.")
    if User.query.filter_by(username=username).first():
        raise RuntimeError("Username sudah digunakan.")
    password = getpass.getpass("Kata sandi: ")
    if len(password) < 12:
        raise RuntimeError("Kata sandi harus minimal 12 karakter.")
    user = User(username=username, password_hash=generate_password_hash(password), role=role)
    db.session.add(user)
    db.session.flush()
    log_activity("account.create", f"Akun {ROLE_NAMES[role]} {username} dibuat.")
    db.session.commit()
    print(f"Akun {username} ({ROLE_NAMES[role]}) dibuat.")


@app.cli.command("rename-head")
def rename_head():
    """Rename the existing Kepala account without exposing credentials."""
    current_username = input("Username Kepala saat ini: ").strip()
    new_username = input("Username Kepala yang baru: ").strip()
    user = User.query.filter_by(username=current_username, role="kepala").first()
    if user is None:
        raise RuntimeError("Akun Kepala dengan username tersebut tidak ditemukan.")
    if len(new_username) < 3 or len(new_username) > 80 or new_username == SYSTEM_USERNAME:
        raise RuntimeError("Username baru harus terdiri dari 3–80 karakter.")
    if User.query.filter(User.username == new_username, User.id != user.id).first():
        raise RuntimeError("Username baru sudah digunakan.")

    user.username = new_username
    db.session.add(ActivityLog(
        actor_id=user.id,
        action="account.rename",
        details=f"Akun Kepala {current_username} berganti nama menjadi {new_username}.",
    ))
    db.session.commit()
    print(f"Username akun Kepala berhasil diubah menjadi {new_username}.")


def active_products_query():
    return Product.query.filter_by(is_active=True)


def active_transactions_query():
    return StockTransaction.query.filter(StockTransaction.cancelled_at.is_(None))


def dashboard_metrics():
    products = active_products_query().all()
    total_stock = sum(product.current_stock for product in products)
    today = date.today()
    incoming = db.session.query(func.coalesce(func.sum(StockTransaction.quantity), 0)).filter(
        StockTransaction.type == "masuk", StockTransaction.cancelled_at.is_(None)
    ).scalar()
    outgoing = db.session.query(func.coalesce(func.sum(StockTransaction.quantity), 0)).filter(
        StockTransaction.type == "keluar", StockTransaction.cancelled_at.is_(None)
    ).scalar()
    low_stock = sorted(
        [p for p in products if p.current_stock < p.minimum_stock],
        key=lambda p: p.minimum_stock - p.current_stock,
        reverse=True,
    )
    today_totals = db.session.query(
        StockTransaction.type,
        func.count(StockTransaction.id).label("transaction_count"),
        func.coalesce(func.sum(StockTransaction.quantity), 0).label("units"),
    ).filter(
        StockTransaction.cancelled_at.is_(None),
        StockTransaction.transaction_date == today,
    ).group_by(StockTransaction.type).all()
    today_transaction_count = sum(row.transaction_count for row in today_totals)
    today_incoming = next((row.units for row in today_totals if row.type == "masuk"), 0)
    today_outgoing = next((row.units for row in today_totals if row.type == "keluar"), 0)
    recent = active_transactions_query().join(Product).filter(
        Product.is_active.is_(True)
    ).order_by(StockTransaction.transaction_date.desc(), StockTransaction.id.desc()).limit(5).all()
    since = today - timedelta(days=29)
    outgoing_products = db.session.query(
        Product, func.sum(StockTransaction.quantity).label("units")
    ).join(StockTransaction).filter(
        Product.is_active.is_(True),
        StockTransaction.type == "keluar",
        StockTransaction.cancelled_at.is_(None),
        StockTransaction.transaction_date >= since,
        StockTransaction.transaction_date <= today,
    ).group_by(Product.id).order_by(func.sum(StockTransaction.quantity).desc()).limit(5).all()
    outgoing_30_days = db.session.query(
        func.coalesce(func.sum(StockTransaction.quantity), 0)
    ).filter(
        StockTransaction.type == "keluar",
        StockTransaction.cancelled_at.is_(None),
        StockTransaction.transaction_date >= since,
        StockTransaction.transaction_date <= today,
    ).scalar()
    active_ids = [product.id for product in products]
    moved_ids = db.session.query(StockTransaction.product_id).filter(
        StockTransaction.type == "keluar",
        StockTransaction.cancelled_at.is_(None),
        StockTransaction.transaction_date >= since,
        StockTransaction.transaction_date <= today,
    ).distinct()
    idle_query = active_products_query().filter(
        Product.is_active.is_(True),
        Product.current_stock > 0,
        ~Product.id.in_(moved_ids),
    )
    idle_product_count = idle_query.count() if active_ids else 0
    idle = idle_query.order_by(Product.current_stock.desc()).limit(8).all() if active_ids else []
    return {
        "product_count": len(products),
        "total_stock": total_stock,
        "incoming": incoming,
        "outgoing": outgoing,
        "today_transaction_count": today_transaction_count,
        "today_incoming": today_incoming,
        "today_outgoing": today_outgoing,
        "outgoing_30_days": outgoing_30_days,
        "low_stock": low_stock,
        "recent": recent,
        "top_outgoing": outgoing_products,
        "idle_products": idle,
        "idle_product_count": idle_product_count,
    }


@app.route("/")
def index():
    return redirect(url_for("dashboard"))


@app.route("/health")
def health():
    return "ok", 200


@app.route("/login", methods=["GET", "POST"])
def login():
    if getattr(g, "current_user", None):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username, is_active=True).first()
        if user and check_password_hash(user.password_hash, password):
            session.clear()
            session["user_id"] = user.id
            session["auth_version"] = user.auth_version
            target = request.args.get("next", "")
            if target.startswith("/") and not target.startswith(("//", "/\\")):
                return redirect(target)
            return redirect(url_for("dashboard"))
        flash("Username atau kata sandi tidak valid.", "danger")
    setup_required = not User.query.filter_by(role="kepala", is_active=True).first()
    return render_template("login.html", setup_required=setup_required)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/account/password", methods=["GET", "POST"])
def change_password():
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not check_password_hash(g.current_user.password_hash, current_password):
            flash("Kata sandi saat ini tidak sesuai.", "danger")
        elif len(new_password) < 12:
            flash("Kata sandi baru harus minimal 12 karakter.", "danger")
        elif new_password != confirm_password:
            flash("Konfirmasi kata sandi tidak cocok.", "danger")
        else:
            g.current_user.password_hash = generate_password_hash(new_password)
            g.current_user.auth_version += 1
            g.current_user.must_change_password = False
            session["auth_version"] = g.current_user.auth_version
            log_activity("account.password", f"{g.current_user.username} mengganti kata sandi.")
            db.session.commit()
            flash("Kata sandi berhasil diganti.", "success")
            return redirect(url_for("dashboard"))
    return render_template("change_password.html")


@app.route("/dashboard")
def dashboard():
    metrics = dashboard_metrics()
    recent_logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(5).all()
    return render_template(
        "dashboard.html", metrics=metrics, recent_logs=recent_logs,
        role=g.current_user.role,
    )


@app.route("/categories")
@roles_required("petugas", "kepala")
def categories():
    all_categories = Category.query.order_by(Category.name).all()
    return render_template("categories.html", categories=all_categories)


@app.route("/categories/<int:category_id>")
@roles_required("petugas", "kepala")
def category_detail(category_id):
    category = db.get_or_404(Category, category_id)
    products = Product.query.filter_by(category_id=category.id, is_active=True).order_by(Product.name).all()
    return render_template("category_detail.html", category=category, products=products)


@app.route("/products")
@roles_required("petugas", "kepala")
def products():
    all_products = active_products_query().order_by(Product.name).all()
    return render_template("products.html", products=all_products)


@app.route("/products/add", methods=["GET", "POST"])
@roles_required("kepala")
def product_add():
    all_categories = Category.query.order_by(Category.name).all()
    if not all_categories:
        flash("Tidak ada kategori yang tersedia.", "warning")
        return redirect(url_for("categories"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category_id = parse_positive_int(request.form.get("category_id"))
        opening_stock_raw = request.form.get("opening_stock", "0")
        minimum_stock = request.form.get("minimum_stock", "5")
        try:
            opening_stock = int(opening_stock_raw)
            minimum_stock = int(minimum_stock)
            if opening_stock < 0 or minimum_stock < 0:
                raise ValueError
        except (TypeError, ValueError):
            opening_stock = minimum_stock = None
        category = db.session.get(Category, category_id) if category_id else None
        if not name or not category or opening_stock is None or minimum_stock is None:
            flash("Isi nama, kategori, stok awal, dan batas minimum dengan benar.", "danger")
            return render_template("product_form.html", categories=all_categories, product=None)
        product = Product(
            name=name, category_id=category.id, current_stock=opening_stock,
            minimum_stock=minimum_stock,
        )
        db.session.add(product)
        db.session.flush()
        if opening_stock:
            db.session.add(StockTransaction(
                product_id=product.id, user_id=g.current_user.id, type="masuk",
                quantity=opening_stock, transaction_date=date.today(),
                notes="Stok awal saat produk dibuat",
            ))
        log_activity("product.create", f"Produk {name} ditambahkan dengan stok awal {opening_stock}.")
        db.session.commit()
        flash("Produk berhasil ditambahkan.", "success")
        return redirect(url_for("category_detail", category_id=category.id))
    return render_template("product_form.html", categories=all_categories, product=None)


@app.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@roles_required("kepala")
def product_edit(product_id):
    product = db.get_or_404(Product, product_id)
    all_categories = Category.query.order_by(Category.name).all()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category_id = parse_positive_int(request.form.get("category_id"))
        minimum_stock = request.form.get("minimum_stock", "")
        category = db.session.get(Category, category_id) if category_id else None
        try:
            minimum_stock = int(minimum_stock)
            if minimum_stock < 0:
                raise ValueError
        except (TypeError, ValueError):
            minimum_stock = None
        if not name or not category or minimum_stock is None:
            flash("Isi nama, kategori, dan batas stok minimum dengan benar.", "danger")
        else:
            old_name = product.name
            product.name = name
            product.category_id = category.id
            product.minimum_stock = minimum_stock
            log_activity("product.update", f"Produk {old_name} diperbarui.")
            db.session.commit()
            flash("Data produk berhasil diperbarui.", "success")
            return redirect(url_for("category_detail", category_id=category.id))
    return render_template("product_form.html", categories=all_categories, product=product)


@app.route("/products/<int:product_id>/deactivate", methods=["POST"])
@roles_required("kepala")
def product_deactivate(product_id):
    product = db.get_or_404(Product, product_id)
    product.is_active = False
    log_activity("product.deactivate", f"Produk {product.name} dinonaktifkan.")
    db.session.commit()
    flash("Produk dinonaktifkan; riwayat transaksinya tetap disimpan.", "success")
    return redirect(url_for("products"))


@app.route("/transactions/add", methods=["GET", "POST"])
@roles_required("petugas", "kepala")
def transaction_add():
    all_products = active_products_query().order_by(Product.name).all()
    if not all_products:
        flash("Belum ada produk aktif.", "warning")
        return redirect(url_for("products"))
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
        if not product or not product.is_active or not quantity or transaction_type not in ("masuk", "keluar") or not transaction_date:
            flash("Periksa kembali produk, jenis transaksi, jumlah, dan tanggal.", "danger")
            return render_template(
                "transaction_form.html", products=all_products, today=date.today().isoformat(),
                default_type=request.args.get("type"),
            )
        if transaction_type == "keluar" and quantity > product.current_stock:
            flash(f"Stok {product.name} hanya {product.current_stock} unit.", "danger")
            return render_template(
                "transaction_form.html", products=all_products, today=date.today().isoformat(),
                default_type=request.args.get("type"),
            )
        product.current_stock += quantity if transaction_type == "masuk" else -quantity
        transaction = StockTransaction(
            product_id=product.id, user_id=g.current_user.id, type=transaction_type,
            quantity=quantity, transaction_date=transaction_date, notes=notes or None,
        )
        db.session.add(transaction)
        db.session.flush()
        log_activity(
            "transaction.create", f"Nota {transaction_type} #{transaction.id}: {product.name} {quantity} unit."
        )
        db.session.commit()
        flash("Transaksi tersimpan dan stok berhasil diperbarui.", "success")
        return redirect(url_for("history"))
    return render_template(
        "transaction_form.html", products=all_products, today=date.today().isoformat(),
        default_type=request.args.get("type"),
    )


@app.route("/transactions/<int:transaction_id>/cancel", methods=["POST"])
@roles_required("kepala")
def transaction_cancel(transaction_id):
    transaction = db.get_or_404(StockTransaction, transaction_id)
    reason = request.form.get("reason", "").strip()
    if transaction.cancelled_at:
        flash("Nota ini sudah dibatalkan.", "warning")
    elif not reason:
        flash("Alasan pembatalan wajib diisi.", "danger")
    elif transaction.type == "masuk" and transaction.product.current_stock < transaction.quantity:
        flash("Stok sudah terpakai; pembatalan ini akan membuat stok negatif.", "danger")
    else:
        if transaction.type == "masuk":
            transaction.product.current_stock -= transaction.quantity
        else:
            transaction.product.current_stock += transaction.quantity
        transaction.cancelled_at = utcnow()
        transaction.cancelled_by_id = g.current_user.id
        transaction.cancel_reason = reason[:255]
        log_activity(
            "transaction.cancel",
            f"Nota #{transaction.id} dibatalkan oleh {g.current_user.username}. Alasan: {reason[:350]}",
        )
        db.session.commit()
        flash("Nota dibatalkan dan stok dikoreksi.", "success")
    return redirect(url_for("history"))


@app.route("/history")
@roles_required("petugas", "kepala", "owner")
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
        start_date=start_date, end_date=end_date,
    )


@app.route("/users", methods=["GET", "POST"])
@roles_required("kepala")
def users():
    new_account = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        if len(username) < 3 or len(username) > 80 or User.query.filter_by(username=username).first():
            flash("Username tidak valid atau sudah digunakan.", "danger")
        else:
            temporary_password = secrets.token_urlsafe(12)
            user = User(
                username=username,
                password_hash=generate_password_hash(temporary_password),
                role="petugas",
                must_change_password=True,
            )
            db.session.add(user)
            db.session.flush()
            log_activity("account.create", f"Akun Petugas {username} dibuat.")
            db.session.commit()
            new_account = {"username": username, "password": temporary_password}
    return render_users_page(new_account)


def render_users_page(new_account=None):
    staff = User.query.filter(User.role == "petugas", User.username != SYSTEM_USERNAME).order_by(User.username).all()
    response = make_response(render_template("users.html", staff=staff, new_account=new_account))
    if new_account:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/users/<int:user_id>/deactivate", methods=["POST"])
@roles_required("kepala")
def user_deactivate(user_id):
    user = db.get_or_404(User, user_id)
    if user.role != "petugas":
        abort(403)
    user.is_active = False
    log_activity("account.deactivate", f"Akun Petugas {user.username} dinonaktifkan.")
    db.session.commit()
    flash("Akun Petugas dinonaktifkan.", "success")
    return redirect(url_for("users"))


@app.route("/users/<int:user_id>/activate", methods=["POST"])
@roles_required("kepala")
def user_activate(user_id):
    user = db.get_or_404(User, user_id)
    if user.role != "petugas":
        abort(403)
    user.is_active = True
    log_activity("account.activate", f"Akun Petugas {user.username} diaktifkan.")
    db.session.commit()
    flash("Akun Petugas diaktifkan kembali.", "success")
    return redirect(url_for("users"))


@app.route("/users/<int:user_id>/reset-password", methods=["POST"])
@roles_required("kepala")
def user_reset_password(user_id):
    user = db.get_or_404(User, user_id)
    if user.role != "petugas":
        abort(403)
    temporary_password = secrets.token_urlsafe(12)
    user.password_hash = generate_password_hash(temporary_password)
    user.auth_version += 1
    user.must_change_password = True
    log_activity("account.password.reset", f"Kata sandi sementara dibuat ulang untuk Petugas {user.username}.")
    db.session.commit()
    return render_users_page({"username": user.username, "password": temporary_password})


@app.route("/activity")
@roles_required("kepala", "owner")
def activity():
    logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(200).all()
    return render_template("activity.html", logs=logs)


@app.route("/reports.csv")
@roles_required("kepala", "owner")
def report_export():
    def safe_csv_text(value):
        value = str(value or "")
        if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Tanggal", "ID nota", "Produk", "Jenis", "Jumlah", "Catatan", "Status", "Alasan pembatalan"])
    rows = StockTransaction.query.join(Product).order_by(
        StockTransaction.transaction_date.desc(), StockTransaction.id.desc()
    ).all()
    for item in rows:
        writer.writerow([
            item.transaction_date.isoformat(), item.id, safe_csv_text(item.product.name), item.type,
            item.quantity, safe_csv_text(item.notes),
            "Dibatalkan" if item.cancelled_at else "Aktif", safe_csv_text(item.cancel_reason),
        ])
    response = make_response("\ufeff" + output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = "attachment; filename=laporan-stok.csv"
    log_activity("report.export", f"Laporan diekspor oleh {g.current_user.username}.")
    db.session.commit()
    return response


@app.errorhandler(403)
def forbidden(error):
    return render_template("403.html"), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)
