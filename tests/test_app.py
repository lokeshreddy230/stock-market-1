import unittest

from app import create_app, db
from app.models import Admin, AIRecommendation, Holding, Transaction, User, WatchlistItem


class StockerAppTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "ADMIN_EMAIL": "admin@example.com",
            "ADMIN_PASSWORD": "AdminSecure123!",
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            db.drop_all()
            db.create_all()
            admin = Admin(email="admin@example.com")
            admin.set_password("AdminSecure123!")
            user = User(name="Test Investor", email="test@example.com", cash_balance=10000)
            user.set_password("SecurePass123")
            db.session.add(admin)
            db.session.add(user)
            demo = User(name="Demo Investor", email="demo@stocker.example.com", cash_balance=100000)
            demo.set_password("Demo123!")
            db.session.add(demo)
            db.session.commit()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def login(self):
        return self.client.post("/login", data={"email": "test@example.com", "password": "SecurePass123"}, follow_redirects=True)

    def test_registration_creates_hashed_user(self):
        response = self.client.post("/register", data={
            "name": "New Investor",
            "email": "new@example.com",
            "password": "SecurePass123",
            "confirm_password": "SecurePass123",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            user = User.query.filter_by(email="new@example.com").one()
            self.assertNotEqual(user.password_hash, "SecurePass123")
            self.assertTrue(user.check_password("SecurePass123"))

    def test_demo_credentials_log_in(self):
        response = self.client.post("/login", data={"email": "demo@stocker.example.com", "password": "Demo123!"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/dashboard", response.headers["Location"])

    def test_buy_then_sell_updates_balance_and_history(self):
        self.login()
        self.client.post("/trade", data={"symbol": "AAPL", "quantity": "2", "side": "BUY"})
        self.client.post("/trade", data={"symbol": "AAPL", "quantity": "1", "side": "SELL"})
        with self.app.app_context():
            user = User.query.filter_by(email="test@example.com").one()
            holding = Holding.query.filter_by(user_id=user.id, symbol="AAPL").one()
            self.assertEqual(holding.quantity, 1)
            self.assertEqual(Transaction.query.filter_by(user_id=user.id).count(), 2)
            self.assertGreater(float(user.cash_balance), 9700)

    def test_buy_rejects_insufficient_funds(self):
        self.login()
        response = self.client.post("/trade", data={"symbol": "NFLX", "quantity": "100", "side": "BUY"}, follow_redirects=True)
        self.assertIn(b"available cash is too low", response.data)
        with self.app.app_context():
            self.assertEqual(Transaction.query.count(), 0)

    def test_watchlist_toggle(self):
        self.login()
        self.client.post("/watchlist", data={"symbol": "NVDA"})
        with self.app.app_context():
            self.assertEqual(WatchlistItem.query.filter_by(symbol="NVDA").count(), 1)
        self.client.post("/watchlist", data={"symbol": "NVDA"})
        with self.app.app_context():
            self.assertEqual(WatchlistItem.query.filter_by(symbol="NVDA").count(), 0)

    def test_authenticated_pages_render(self):
        self.login()
        for path in ("/dashboard", "/markets", "/trade", "/portfolio", "/watchlist", "/transactions", "/profile", "/api/market/AAPL"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_public_pages_render(self):
        for path in ("/", "/register", "/login", "/forgot-password", "/about", "/contact"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_analysis_is_unavailable_for_demo_prices(self):
        self.login()
        response = self.client.get("/api/analysis/NVDA")
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["recommendation"], "INSUFFICIENT DATA")
        self.assertFalse(result["data_is_live"])
        self.assertIsNone(result["confidence"])
        with self.app.app_context():
            saved = AIRecommendation.query.filter_by(symbol="NVDA").one()
            self.assertEqual(saved.recommendation, "INSUFFICIENT DATA")
            self.assertIsNone(saved.confidence)

    def test_market_history_validates_periods(self):
        self.login()
        response = self.client.get("/api/market/AAPL/history?period=decade")
        self.assertEqual(response.status_code, 400)
        response = self.client.get("/api/market/AAPL/history?period=1w")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["period"], "1w")

    def test_admin_is_separate_and_can_manage_customer_activation(self):
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        response = self.client.post("/admin/login", data={
            "email": "admin@example.com",
            "password": "AdminSecure123!",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin", response.headers["Location"])
        self.assertEqual(self.client.get("/dashboard").status_code, 302)
        with self.app.app_context():
            user = User.query.filter_by(email="test@example.com").one()
            user_id = user.id
        response = self.client.post(f"/admin/customers/{user_id}/toggle")
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            user = User.query.filter_by(email="test@example.com").one()
            self.assertFalse(user.is_active)

    def test_admin_login_page_renders_for_authenticated_customer(self):
        self.login()
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Administrator sign in", response.data)

    def test_failed_password_signins_are_rate_limited(self):
        for _ in range(5):
            self.client.post("/login", data={"email": "test@example.com", "password": "wrong"})
        response = self.client.post("/login", data={"email": "test@example.com", "password": "SecurePass123"})
        self.assertIn(b"temporarily unavailable", response.data)
        with self.app.app_context():
            self.assertTrue(Admin.query.filter_by(email="admin@example.com").one().check_password("AdminSecure123!"))


if __name__ == "__main__":
    unittest.main()
