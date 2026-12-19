import os
import re
import tempfile
import unittest
from pathlib import Path

from werkzeug.security import generate_password_hash

_test_database = tempfile.NamedTemporaryFile(prefix="nusa-tech-tests-", suffix=".sqlite", delete=False)
_test_database.close()
os.environ["INVENTORY_TEST_DATABASE_URI"] = "sqlite:///" + Path(_test_database.name).as_posix()

import app as inventory

TEST_CREDENTIAL = "-".join(("test", "only", "passphrase"))


class RoleWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inventory.app.config.update(
            TESTING=True,
            SECRET_KEY="test-secret",
        )

    def setUp(self):
        with inventory.app.app_context():
            inventory.db.drop_all()
            inventory.db.create_all()
            inventory.upgrade_schema()
            category = inventory.Category(name="Perangkat")
            inventory.db.session.add(category)
            for role in ("petugas", "kepala", "owner"):
                inventory.db.session.add(inventory.User(
                    username=role,
                    password_hash=generate_password_hash(TEST_CREDENTIAL),
                    role=role,
                ))
            inventory.db.session.flush()
            product = inventory.Product(
                name="Keyboard", category_id=category.id,
                current_stock=10, minimum_stock=5,
            )
            inventory.db.session.add(product)
            inventory.db.session.flush()
            self.product_id = product.id
            self.category_id = category.id
            head = inventory.User.query.filter_by(username="kepala").one()
            inventory.db.session.add(inventory.StockTransaction(
                product_id=product.id, user_id=head.id, type="masuk", quantity=10,
            ))
            inventory.db.session.commit()
        self.client = inventory.app.test_client()

    def tearDown(self):
        with inventory.app.app_context():
            inventory.db.session.remove()
            inventory.db.drop_all()
            inventory.db.engine.dispose()

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("INVENTORY_TEST_DATABASE_URI", None)
        if os.path.exists(_test_database.name):
            os.remove(_test_database.name)

    def csrf(self, path):
        response = self.client.get(path)
        self.assertIn(response.status_code, (200, 302))
        token = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(token, path)
        return token.group(1).decode()

    def login(self, role):
        token = self.csrf("/login")
        return self.client.post(
            "/login",
            data={
                "username": role,
                "password": TEST_CREDENTIAL,
                "csrf_token": token,
            },
        )

    def test_role_dashboards_embed_kpis_in_four_data_cards(self):
        kpis = {
            "petugas": (
                b"Nota hari ini",
                b"Barang masuk hari ini",
                b"Barang keluar hari ini",
                b"Produk stok menipis",
            ),
            "kepala": (
                b"Produk aktif",
                b"Stok di bawah minimum",
                b"Transaksi hari ini",
                b"Pergerakan stok hari ini",
            ),
            "owner": (
                b"Produk aktif",
                b"Total persediaan",
                b"Barang keluar 30 hari",
                b"Produk tanpa stok keluar",
            ),
        }
        for role in ("petugas", "kepala", "owner"):
            self.client = inventory.app.test_client()
            self.login(role)
            response = self.client.get("/dashboard")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data.count(b'class="dash-card"'), 4)
            self.assertNotIn(b'class="stat"', response.data)
            for label in kpis[role]:
                self.assertIn(label, response.data)

    def test_dashboard_kpis_exclude_cancelled_and_out_of_period_transactions(self):
        with inventory.app.app_context():
            head = inventory.User.query.filter_by(username="kepala").one()
            today = inventory.date.today()
            outgoing = inventory.StockTransaction(
                product_id=self.product_id, user_id=head.id, type="keluar",
                quantity=4, transaction_date=today,
            )
            cancelled = inventory.StockTransaction(
                product_id=self.product_id, user_id=head.id, type="keluar",
                quantity=6, transaction_date=today, cancelled_at=inventory.utcnow(),
            )
            old = inventory.StockTransaction(
                product_id=self.product_id, user_id=head.id, type="keluar",
                quantity=8, transaction_date=today - inventory.timedelta(days=30),
            )
            idle_product = inventory.Product(
                name="Mouse", category_id=self.category_id,
                current_stock=3, minimum_stock=5,
            )
            inventory.db.session.add_all([outgoing, cancelled, old, idle_product])
            inventory.db.session.commit()

            metrics = inventory.dashboard_metrics()

        self.assertEqual(metrics["today_transaction_count"], 2)
        self.assertEqual(metrics["today_incoming"], 10)
        self.assertEqual(metrics["today_outgoing"], 4)
        self.assertEqual(metrics["outgoing_30_days"], 4)
        self.assertEqual(metrics["idle_product_count"], 1)
        self.assertEqual(len(metrics["idle_products"]), 1)

    def test_role_permissions_are_enforced_by_routes(self):
        self.login("petugas")
        self.assertEqual(self.client.get("/products").status_code, 200)
        self.assertEqual(self.client.get("/users").status_code, 403)
        self.assertEqual(self.client.get("/activity").status_code, 403)
        self.assertEqual(self.client.get("/products/add").status_code, 403)

        self.client = inventory.app.test_client()
        self.login("owner")
        self.assertEqual(self.client.get("/history").status_code, 200)
        self.assertEqual(self.client.get("/reports.csv").status_code, 200)
        self.assertEqual(self.client.get("/products").status_code, 403)
        self.assertEqual(self.client.get("/transactions/add").status_code, 403)
        self.assertEqual(self.client.get("/users").status_code, 403)

    def test_head_can_cancel_note_with_reason_and_correct_stock(self):
        self.login("kepala")
        token = self.csrf("/transactions/add")
        response = self.client.post(
            "/transactions/add",
            data={
                "csrf_token": token,
                "product_id": self.product_id,
                "type": "masuk",
                "quantity": "3",
                "transaction_date": "2026-12-17",
                "notes": "Restock",
            },
        )
        self.assertEqual(response.status_code, 302)
        with inventory.app.app_context():
            product = inventory.db.session.get(inventory.Product, self.product_id)
            transaction = inventory.StockTransaction.query.order_by(inventory.StockTransaction.id.desc()).first()
            self.assertEqual(product.current_stock, 13)
        token = self.csrf("/history")
        response = self.client.post(
            f"/transactions/{transaction.id}/cancel",
            data={"csrf_token": token, "reason": "Input ganda"},
        )
        self.assertEqual(response.status_code, 302)
        with inventory.app.app_context():
            product = inventory.db.session.get(inventory.Product, self.product_id)
            transaction = inventory.db.session.get(inventory.StockTransaction, transaction.id)
            self.assertEqual(product.current_stock, 10)
            self.assertEqual(transaction.cancel_reason, "Input ganda")
            self.assertEqual(inventory.ActivityLog.query.filter_by(action="transaction.cancel").count(), 1)

    def test_petugas_created_by_head_must_change_temporary_password(self):
        self.login("kepala")
        token = self.csrf("/users")
        response = self.client.post(
            "/users",
            data={"csrf_token": token, "username": "sari"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Kata sandi sementara", response.data)
        with inventory.app.app_context():
            staff = inventory.User.query.filter_by(username="sari").one()
            self.assertTrue(staff.must_change_password)

    def test_password_reset_revokes_existing_staff_session(self):
        staff_client = inventory.app.test_client()
        token = re.search(
            rb'name="csrf_token" value="([^"]+)"',
            staff_client.get("/login").data,
        ).group(1).decode()
        staff_client.post(
            "/login",
            data={
                "csrf_token": token,
                "username": "petugas",
                "password": TEST_CREDENTIAL,
            },
        )
        self.login("kepala")
        token = self.csrf("/users")
        response = self.client.post(
            "/users/1/reset-password",
            data={"csrf_token": token},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(staff_client.get("/dashboard").status_code, 302)

    def test_head_username_can_be_changed_with_audit_log(self):
        result = inventory.app.test_cli_runner().invoke(
            args=["rename-head"],
            input="kepala\nkepala-baru\n",
        )
        self.assertEqual(result.exit_code, 0, result.output)
        with inventory.app.app_context():
            renamed = inventory.User.query.filter_by(username="kepala-baru").one()
            self.assertEqual(renamed.role, "kepala")
            self.assertEqual(
                inventory.ActivityLog.query.filter_by(action="account.rename").count(),
                1,
            )

    def test_owner_export_neutralizes_spreadsheet_formulas(self):
        with inventory.app.app_context():
            product = inventory.db.session.get(inventory.Product, self.product_id)
            product.name = "=1+1"
            inventory.db.session.commit()
        self.login("owner")
        response = self.client.get("/reports.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"'=1+1", response.data)

    def test_existing_database_upgrade_preserves_inventory_rows(self):
        with inventory.app.app_context():
            inventory.db.drop_all()
            connection = inventory.db.engine.raw_connection()
            cursor = connection.cursor()
            cursor.executescript(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY,
                    username VARCHAR(80) NOT NULL UNIQUE,
                    password_hash VARCHAR(255) NOT NULL
                );
                CREATE TABLE categories (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(100) NOT NULL UNIQUE
                );
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(120) NOT NULL,
                    category_id INTEGER NOT NULL,
                    current_stock INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE stock_transactions (
                    id INTEGER PRIMARY KEY,
                    product_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    type VARCHAR(10) NOT NULL,
                    quantity INTEGER NOT NULL,
                    transaction_date DATE NOT NULL,
                    notes VARCHAR(255),
                    created_at DATETIME NOT NULL
                );
                INSERT INTO users VALUES (1, 'old-user', 'old-hash');
                INSERT INTO categories VALUES (1, 'Perangkat');
                INSERT INTO products VALUES (1, 'Mouse', 1, 7);
                INSERT INTO stock_transactions VALUES
                    (1, 1, 1, 'masuk', 7, '2026-12-01', 'stok lama', '2026-12-01 10:00:00');
                """
            )
            connection.commit()
            connection.close()
            inventory.db.create_all()
            inventory.upgrade_schema()
            migrated_user = inventory.db.session.get(inventory.User, 1)
            migrated_product = inventory.db.session.get(inventory.Product, 1)
            migrated_transaction = inventory.db.session.get(inventory.StockTransaction, 1)
            self.assertEqual(migrated_user.role, "petugas")
            self.assertTrue(migrated_user.is_active)
            self.assertEqual(migrated_product.current_stock, 7)
            self.assertEqual(migrated_product.minimum_stock, 5)
            self.assertEqual(migrated_transaction.notes, "stok lama")
            self.assertIsNone(migrated_transaction.cancelled_at)


if __name__ == "__main__":
    unittest.main()
