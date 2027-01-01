"""End-to-end test. Run: python3 test_app.py"""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["OWNER_MOBILE"] = "9000000001"
os.environ["OWNER_PASSWORD"] = "test-only-password"
import app  # noqa: E402


class FlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.init_db()
        app.Handler.log_message = lambda *a: None
        cls.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body=None, token=None, expect=200):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode())
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req) as res:
                status, raw = res.status, res.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        self.assertEqual(status, expect, f"{path}: {raw[:200]}")
        return json.loads(raw) if raw[:1] == b"{" else raw

    def test_full_flow(self):
        owner = self.call("/api/login", {"mobile": "9000000001", "password": "test-only-password"})["token"]
        seller = self.call("/api/register", {"name": "Lakshmi", "mobile": "9000000002", "password": "password-1"})["token"]
        buyer = self.call("/api/register", {"name": "Ravi", "mobile": "9000000003", "password": "password-2"})["token"]
        item = {"name": "Gongura pickle", "category": "Home foods", "price": 220, "pack": "500 g"}

        # Cannot sell before approval, and buyers cannot use owner screens
        self.call("/api/seller/products", item, seller, 403)
        self.call("/api/owner/requests", None, buyer, 403)

        form = {"shop": "Lakshmi's Kitchen", "place": "Guntur", "selling": "Pickles",
                "fssai": "12345678901234", "confirm": True}
        self.call("/api/seller-requests", form, seller)
        self.call("/api/seller-requests", form, seller, 409)
        rid = self.call("/api/owner/requests", None, owner)["requests"][0]["id"]
        self.call(f"/api/owner/requests/{rid}/approve", {}, owner)

        pid = self.call("/api/seller/products", item, seller)["id"]
        # Hidden from buyers until the owner sets the shop price
        self.assertEqual(self.call("/api/products")["products"], [])
        self.call("/api/orders", {"address": "Main road", "payment": "cod",
                  "items": [{"id": pid, "qty": 1}]}, buyer, 409)
        price_url = f"/api/owner/products/{pid}/price"
        self.call(price_url, {"price": 250}, seller, 403)
        self.call(price_url, {"price": 200}, owner, 400)
        self.call(price_url, {"price": 250}, owner)
        listed = self.call("/api/products?category=Home+foods")["products"]
        self.assertEqual(listed[0]["price"], 25000)
        self.assertNotIn("seller_price", listed[0])
        self.assertNotIn("seller_price", self.call(f"/api/products/{pid}"))

        # The browser's price is ignored
        order = self.call("/api/orders", {"address": "Main road", "payment": "cod",
                          "items": [{"id": pid, "qty": 2, "price": 1}]}, buyer)
        self.assertEqual(order["total"], 2 * 25000 + app.DELIVERY_PAISE)

        line = self.call("/api/seller/orders", None, seller)["items"][0]
        self.call(f"/api/seller/items/{line['id']}", {"status": "delivered"}, buyer, 403)
        self.call(f"/api/seller/items/{line['id']}", {"status": "delivered"}, seller)
        self.assertEqual(self.call("/api/orders", None, buyer)["orders"][0]["items"][0]["status"], "delivered")

        self.assertEqual((line["price"], line["seller_price"]), (25000, 22000))
        shares = self.call("/api/owner/commission", None, owner)["sellers"][0]
        self.assertEqual((shares["sales"], shares["seller_share"]), (50000, 44000))
        self.call("/api/owner/commission", None, seller, 403)

        # Online payment is not accepted
        self.call("/api/orders", {"address": "Main road", "payment": "upi",
                  "items": [{"id": pid, "qty": 1}]}, buyer, 400)
        self.call("/api/orders", {"address": "Main road", "payment": "cod",
                  "items": [{"id": pid, "qty": 1}]}, buyer)

        # Account deletion waits for open orders, then removes the login
        self.call("/api/account/delete", {"password": "password-2"}, buyer, 409)
        for line in self.call("/api/seller/orders", None, seller)["items"]:
            if line["status"] == "placed":
                self.call(f"/api/seller/items/{line['id']}", {"status": "delivered"}, seller)
        self.call("/api/account/delete", {"password": "password-2"}, buyer)
        self.call("/api/me", None, buyer, 401)
        self.call("/api/login", {"mobile": "9000000003", "password": "password-2"}, expect=401)

        for path in ("/manifest.webmanifest", "/sw.js", "/icon-512.png",
                     "/.well-known/assetlinks.json", "/privacy.html"):
            self.call(path)

        sid = self.call("/api/owner/sellers", None, owner)["sellers"][0]["id"]
        self.call(f"/api/owner/sellers/{sid}/remove", {}, owner)
        self.assertEqual(self.call("/api/products")["products"], [])

        # Static files work, and files outside the static folder are not served
        self.assertIn(b"Sreemathi", self.call("/"))
        self.call("/../app.py", expect=404)

        for _ in range(5):
            self.call("/api/login", {"mobile": "9000000002", "password": "wrong"}, expect=401)
        self.call("/api/login", {"mobile": "9000000002", "password": "wrong"}, expect=429)


if __name__ == "__main__":
    unittest.main()
