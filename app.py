"""Sreemathi Subhikshaa - backend. Python 3.9+ standard library only."""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
DATA = Path(os.environ.get("DATA_DIR", BASE / "data"))
UPLOADS = DATA / "uploads"
DB = DATA / "shop.db"

CATEGORIES = ["Millets", "Dry fruits", "Nuts", "Traditional foods", "Home foods"]
DELIVERY_PAISE = 4000  # flat delivery charge per order
SESSION_SECONDS = 30 * 24 * 3600
MAX_BODY = 4 * 1024 * 1024
failed_logins = {}  # mobile -> [times]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, mobile TEXT NOT NULL UNIQUE,
  salt BLOB NOT NULL, pw BLOB NOT NULL, role TEXT NOT NULL DEFAULT 'buyer',
  shop TEXT);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS requests(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, shop TEXT NOT NULL,
  place TEXT NOT NULL, selling TEXT NOT NULL, fssai TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS products(
  id INTEGER PRIMARY KEY, seller_id INTEGER NOT NULL, name TEXT NOT NULL,
  category TEXT NOT NULL, price INTEGER NOT NULL, pack TEXT NOT NULL,
  ingredients TEXT, made_on TEXT, best_before TEXT, photo TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  sale_price INTEGER);  -- shop price set by the owner; price is the seller's rate
CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY, buyer_id INTEGER NOT NULL, address TEXT NOT NULL,
  payment TEXT NOT NULL, delivery INTEGER NOT NULL, total INTEGER NOT NULL,
  created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
  seller_id INTEGER NOT NULL, name TEXT NOT NULL, pack TEXT NOT NULL,
  price INTEGER NOT NULL, qty INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'placed',
  seller_price INTEGER NOT NULL DEFAULT 0);
"""


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def connect():
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def init_db():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    con = connect()
    with con:
        con.executescript(SCHEMA)
        for table, column, kind in (("products", "sale_price", "INTEGER"),
                                    ("items", "seller_price", "INTEGER NOT NULL DEFAULT 0")):
            if column not in {c["name"] for c in con.execute(f"PRAGMA table_info({table})")}:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        if not con.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():
            mobile = os.environ.get("OWNER_MOBILE", "")
            password = os.environ.get("OWNER_PASSWORD", "")
            if not re.fullmatch(r"[6-9]\d{9}", mobile) or len(password) < 8:
                raise SystemExit(
                    "First start: set OWNER_MOBILE (10 digits) and "
                    "OWNER_PASSWORD (8+ characters).")
            salt = secrets.token_bytes(16)
            con.execute(
                "INSERT INTO users(name,mobile,salt,pw,role,shop) VALUES(?,?,?,?,?,?)",
                ("Owner", mobile, salt, hash_pw(password, salt), "owner",
                 "Sreemathi Subhikshaa"))
    con.close()


def text(body, key, label, maximum=100, required=True):
    value = body.get(key, "")
    if not isinstance(value, str):
        raise ApiError(f"{label} is not valid")
    value = value.strip()
    if required and not value:
        raise ApiError(f"{label} is required")
    if len(value) > maximum:
        raise ApiError(f"{label} is too long")
    return value


def day(body, key, label):
    value = text(body, key, label, 10, required=False)
    if value:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ApiError(f"{label} is not a valid date")
    return value


def save_photo(data_url):
    if not data_url:
        return None
    match = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)", str(data_url))
    if not match:
        raise ApiError("Photo must be a JPG or PNG")
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except binascii.Error:
        raise ApiError("Photo could not be read")
    if len(raw) > 2 * 1024 * 1024:
        raise ApiError("Photo must be smaller than 2 MB")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = "png"
    elif raw.startswith(b"\xff\xd8\xff"):
        ext = "jpg"
    else:
        raise ApiError("Photo must be a JPG or PNG")
    name = f"{secrets.token_hex(16)}.{ext}"
    (UPLOADS / name).write_bytes(raw)
    return f"/uploads/{name}"


def public_user(u):
    return {"id": u["id"], "name": u["name"], "mobile": u["mobile"],
            "role": u["role"], "shop": u["shop"]}


def need(user, *roles):
    if not user:
        raise ApiError("Please sign in", 401)
    if roles and user["role"] not in roles:
        raise ApiError("You do not have access to this", 403)
    return user


def new_session(con, user_id):
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
    con.execute("INSERT INTO sessions VALUES(?,?,?)",
                (token_hash(token), user_id, int(time.time()) + SESSION_SECONDS))
    return token


# ---------- API handlers: (con, user, body, match, query) ----------

def register(con, user, body, m, q):
    name = text(body, "name", "Name", 60)
    mobile = text(body, "mobile", "Mobile number", 10)
    password = body.get("password", "")
    if not re.fullmatch(r"[6-9]\d{9}", mobile):
        raise ApiError("Enter a 10-digit mobile number")
    if not isinstance(password, str) or not 8 <= len(password) <= 100:
        raise ApiError("Password must be at least 8 characters")
    salt = secrets.token_bytes(16)
    try:
        cur = con.execute("INSERT INTO users(name,mobile,salt,pw) VALUES(?,?,?,?)",
                          (name, mobile, salt, hash_pw(password, salt)))
    except sqlite3.IntegrityError:
        raise ApiError("This mobile number already has an account", 409)
    u = con.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
    return {"token": new_session(con, u["id"]), "user": public_user(u)}


def login(con, user, body, m, q):
    mobile = text(body, "mobile", "Mobile number", 10)
    password = str(body.get("password", ""))[:100]
    recent = [t for t in failed_logins.get(mobile, []) if t > time.time() - 900]
    if len(recent) >= 5:
        raise ApiError("Too many wrong tries. Wait 15 minutes.", 429)
    u = con.execute("SELECT * FROM users WHERE mobile=?", (mobile,)).fetchone()
    if not u or not hmac.compare_digest(u["pw"], hash_pw(password, u["salt"])):
        failed_logins[mobile] = recent + [time.time()]
        raise ApiError("Wrong mobile number or password", 401)
    failed_logins.pop(mobile, None)
    return {"token": new_session(con, u["id"]), "user": public_user(u)}


def me(con, user, body, m, q):
    need(user)
    req = con.execute("SELECT status FROM requests WHERE user_id=? ORDER BY id DESC",
                      (user["id"],)).fetchone()
    return {"user": public_user(user), "request": req["status"] if req else None}


PRODUCT_SQL = """SELECT p.id, p.seller_id, p.name, p.category, p.sale_price AS price,
  p.price AS seller_price, p.pack, p.ingredients, p.made_on, p.best_before, p.photo,
  u.shop AS shop, u.role AS seller_role,
  (SELECT fssai FROM requests r WHERE r.user_id=p.seller_id AND r.status='approved'
   ORDER BY r.id DESC LIMIT 1) AS fssai
  FROM products p JOIN users u ON u.id=p.seller_id
  WHERE p.active=1 AND p.sale_price IS NOT NULL AND u.role IN ('seller','owner')"""


def for_buyer(row):
    """Buyers never receive the seller's own rate."""
    return {k: row[k] for k in row.keys() if k != "seller_price"}


def products(con, user, body, m, q):
    sql, args = PRODUCT_SQL, []
    category = q.get("category", [""])[0]
    search = q.get("q", [""])[0].strip()[:60]
    if category:
        sql += " AND p.category=?"
        args.append(category)
    if search:
        sql += " AND (p.name LIKE ? OR u.shop LIKE ?)"
        args += [f"%{search}%"] * 2
    rows = con.execute(sql + " ORDER BY p.id DESC", args).fetchall()
    return {"categories": CATEGORIES, "products": [for_buyer(r) for r in rows],
            "delivery": DELIVERY_PAISE}


def product(con, user, body, m, q):
    row = con.execute(PRODUCT_SQL + " AND p.id=?", (int(m.group(1)),)).fetchone()
    if not row:
        raise ApiError("Product not found", 404)
    return for_buyer(row)


def request_to_sell(con, user, body, m, q):
    need(user, "buyer")
    if con.execute("SELECT 1 FROM requests WHERE user_id=? AND status='pending'",
                   (user["id"],)).fetchone():
        raise ApiError("Your request is already waiting for approval", 409)
    fssai = text(body, "fssai", "FSSAI number", 14)
    if not re.fullmatch(r"\d{14}", fssai):
        raise ApiError("FSSAI number must be 14 digits")
    if body.get("confirm") is not True:
        raise ApiError("Please tick the food quality box")
    con.execute(
        "INSERT INTO requests(user_id,shop,place,selling,fssai,created) VALUES(?,?,?,?,?,?)",
        (user["id"], text(body, "shop", "Shop name", 60),
         text(body, "place", "Village or town", 100),
         text(body, "selling", "What you will sell", 200), fssai, int(time.time())))
    return {"ok": True}


def list_requests(con, user, body, m, q):
    need(user, "owner")
    rows = con.execute(
        """SELECT r.*, u.name, u.mobile FROM requests r JOIN users u ON u.id=r.user_id
           ORDER BY r.status='pending' DESC, r.id DESC""").fetchall()
    return {"requests": [dict(r) for r in rows]}


def decide_request(con, user, body, m, q):
    need(user, "owner")
    rid, action = int(m.group(1)), m.group(2)
    r = con.execute("SELECT * FROM requests WHERE id=? AND status='pending'", (rid,)).fetchone()
    if not r:
        raise ApiError("Request not found or already decided", 404)
    status = "approved" if action == "approve" else "declined"
    con.execute("UPDATE requests SET status=? WHERE id=?", (status, rid))
    if status == "approved":
        con.execute("UPDATE users SET role='seller', shop=? WHERE id=?",
                    (r["shop"], r["user_id"]))
    return {"status": status}


def list_sellers(con, user, body, m, q):
    need(user, "owner")
    rows = con.execute("SELECT id,name,mobile,shop FROM users WHERE role='seller'").fetchall()
    return {"sellers": [dict(r) for r in rows]}


def remove_seller(con, user, body, m, q):
    need(user, "owner")
    cur = con.execute("UPDATE users SET role='buyer' WHERE id=? AND role='seller'",
                      (int(m.group(1)),))
    if not cur.rowcount:
        raise ApiError("Seller not found", 404)
    con.execute("UPDATE products SET active=0 WHERE seller_id=?", (int(m.group(1)),))
    return {"ok": True}


def paise(value):
    try:
        amount = round(float(value) * 100)
    except (TypeError, ValueError, OverflowError):
        raise ApiError("Enter a price in rupees")
    if not 100 <= amount <= 10_000_000:
        raise ApiError("Price must be between ₹1 and ₹1,00,000")
    return amount


def owner_products(con, user, body, m, q):
    need(user, "owner")
    rows = con.execute(
        """SELECT p.id,p.name,p.pack,p.price,p.sale_price,u.shop FROM products p
           JOIN users u ON u.id=p.seller_id WHERE p.active=1 AND u.role='seller'
           ORDER BY p.sale_price IS NOT NULL, p.id DESC""").fetchall()
    return {"products": [dict(r) for r in rows]}


def set_sale_price(con, user, body, m, q):
    need(user, "owner")
    amount = paise(body.get("price"))
    p = con.execute("SELECT price FROM products WHERE id=? AND active=1", (int(m.group(1)),)).fetchone()
    if not p:
        raise ApiError("Product not found", 404)
    if amount < p["price"]:
        raise ApiError("Shop price cannot be less than the seller's price")
    con.execute("UPDATE products SET sale_price=? WHERE id=?", (amount, int(m.group(1))))
    return {"ok": True}


def owner_commission(con, user, body, m, q):
    need(user, "owner")
    rows = con.execute(
        """SELECT u.shop, u.mobile, SUM(i.price*i.qty) AS sales,
                  SUM(i.seller_price*i.qty) AS seller_share FROM items i
           JOIN users u ON u.id=i.seller_id
           WHERE i.status='delivered' AND i.seller_id<>? GROUP BY i.seller_id""",
        (user["id"],)).fetchall()
    return {"sellers": [dict(r) for r in rows]}


def add_product(con, user, body, m, q):
    need(user, "seller", "owner")
    category = text(body, "category", "Category", 40)
    if category not in CATEGORIES:
        raise ApiError("Choose a category from the list")
    price = paise(body.get("price"))
    fields = (user["id"], text(body, "name", "Product name", 80), category, price,
              text(body, "pack", "Pack size", 30),
              text(body, "ingredients", "Ingredients", 300, False),
              day(body, "made_on", "Made on"), day(body, "best_before", "Best before"),
              save_photo(body.get("photo")),
              price if user["role"] == "owner" else None)
    cur = con.execute(
        """INSERT INTO products(seller_id,name,category,price,pack,ingredients,
           made_on,best_before,photo,sale_price) VALUES(?,?,?,?,?,?,?,?,?,?)""", fields)
    return {"id": cur.lastrowid}


def my_products(con, user, body, m, q):
    need(user, "seller", "owner")
    rows = con.execute("SELECT * FROM products WHERE seller_id=? AND active=1 ORDER BY id DESC",
                       (user["id"],)).fetchall()
    return {"products": [dict(r) for r in rows]}


def delete_product(con, user, body, m, q):
    need(user, "seller", "owner")
    sql, args = "UPDATE products SET active=0 WHERE id=?", [int(m.group(1))]
    if user["role"] != "owner":
        sql += " AND seller_id=?"
        args.append(user["id"])
    if not con.execute(sql, args).rowcount:
        raise ApiError("Product not found", 404)
    return {"ok": True}


def place_order(con, user, body, m, q):
    need(user)
    address = text(body, "address", "Delivery address", 300)
    payment = body.get("payment")
    if payment != "cod":
        raise ApiError("Only cash on delivery is available")
    cart = body.get("items")
    if not isinstance(cart, list) or not 1 <= len(cart) <= 50:
        raise ApiError("Your cart is empty")
    lines = []
    for line in cart:
        try:
            pid, qty = int(line["id"]), int(line["qty"])
        except (TypeError, KeyError, ValueError):
            raise ApiError("Cart is not valid")
        if not 1 <= qty <= 50:
            raise ApiError("Quantity must be 1 to 50")
        # Price always comes from the database, never from the browser.
        p = con.execute(PRODUCT_SQL + " AND p.id=?", (pid,)).fetchone()
        if not p:
            raise ApiError("A product in your cart is no longer available", 409)
        lines.append((p, qty))
    total = sum(p["price"] * qty for p, qty in lines) + DELIVERY_PAISE
    cur = con.execute(
        "INSERT INTO orders(buyer_id,address,payment,delivery,total,created) VALUES(?,?,?,?,?,?)",
        (user["id"], address, payment, DELIVERY_PAISE, total, int(time.time())))
    for p, qty in lines:
        con.execute(
            "INSERT INTO items(order_id,product_id,seller_id,name,pack,price,qty,seller_price) VALUES(?,?,?,?,?,?,?,?)",
            (cur.lastrowid, p["id"], p["seller_id"], p["name"], p["pack"], p["price"], qty, p["seller_price"]))
    return {"order": cur.lastrowid, "total": total}


def delete_account(con, user, body, m, q):
    need(user, "buyer", "seller")
    password = str(body.get("password", ""))[:100]
    if not hmac.compare_digest(user["pw"], hash_pw(password, user["salt"])):
        raise ApiError("Wrong password", 403)
    if con.execute("""SELECT 1 FROM items i JOIN orders o ON o.id=i.order_id
                      WHERE (o.buyer_id=? OR i.seller_id=?) AND i.status='placed'""", (user["id"], user["id"])).fetchone():
        raise ApiError("Finish or cancel your open orders first", 409)
    uid = user["id"]
    for p in con.execute("SELECT photo FROM products WHERE seller_id=? AND photo IS NOT NULL", (uid,)):
        (UPLOADS / Path(p["photo"]).name).unlink(missing_ok=True)
    con.execute("UPDATE products SET active=0, photo=NULL, ingredients='' WHERE seller_id=?", (uid,))
    con.execute("DELETE FROM requests WHERE user_id=?", (uid,))
    con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    # Order amounts stay for accounts; personal details are removed.
    con.execute("UPDATE orders SET address='' WHERE buyer_id=?", (uid,))
    con.execute("UPDATE users SET name='Deleted user', mobile=?, shop=NULL, role='deleted', salt=?, pw=? WHERE id=?",
                (f"deleted-{uid}", secrets.token_bytes(16), secrets.token_bytes(32), uid))
    return {"ok": True}


def my_orders(con, user, body, m, q):
    need(user)
    orders = [dict(o) for o in con.execute(
        "SELECT * FROM orders WHERE buyer_id=? ORDER BY id DESC", (user["id"],))]
    for o in orders:
        o["items"] = [dict(i) for i in con.execute(
            "SELECT name,pack,price,qty,status FROM items WHERE order_id=?", (o["id"],))]
    return {"orders": orders}


def seller_orders(con, user, body, m, q):
    need(user, "seller", "owner")
    rows = con.execute(
        """SELECT i.id,i.order_id,i.name,i.pack,i.price,i.seller_price,i.qty,i.status,o.address,o.payment,
                  u.name AS buyer,u.mobile AS buyer_mobile
           FROM items i JOIN orders o ON o.id=i.order_id JOIN users u ON u.id=o.buyer_id
           WHERE i.seller_id=? ORDER BY i.id DESC""", (user["id"],)).fetchall()
    return {"items": [dict(r) for r in rows]}


def update_item(con, user, body, m, q):
    need(user, "seller", "owner")
    status = body.get("status")
    if status not in ("delivered", "cancelled"):
        raise ApiError("Status is not valid")
    cur = con.execute("UPDATE items SET status=? WHERE id=? AND seller_id=? AND status='placed'",
                      (status, int(m.group(1)), user["id"]))
    if not cur.rowcount:
        raise ApiError("Order not found or already closed", 404)
    return {"ok": True}


ROUTES = [
    ("POST", r"/api/register", register),
    ("POST", r"/api/login", login),
    ("GET", r"/api/me", me),
    ("GET", r"/api/products", products),
    ("GET", r"/api/products/(\d{1,9})", product),
    ("POST", r"/api/seller-requests", request_to_sell),
    ("GET", r"/api/owner/requests", list_requests),
    ("POST", r"/api/owner/requests/(\d{1,9})/(approve|decline)", decide_request),
    ("GET", r"/api/owner/sellers", list_sellers),
    ("POST", r"/api/owner/sellers/(\d{1,9})/remove", remove_seller),
    ("GET", r"/api/owner/products", owner_products),
    ("POST", r"/api/owner/products/(\d{1,9})/price", set_sale_price),
    ("GET", r"/api/owner/commission", owner_commission),
    ("POST", r"/api/seller/products", add_product),
    ("GET", r"/api/seller/products", my_products),
    ("POST", r"/api/seller/products/(\d{1,9})/delete", delete_product),
    ("GET", r"/api/seller/orders", seller_orders),
    ("POST", r"/api/seller/items/(\d{1,9})", update_item),
    ("POST", r"/api/orders", place_order),
    ("GET", r"/api/orders", my_orders),
    ("POST", r"/api/account/delete", delete_account),
]

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
         ".json": "application/json", ".webmanifest": "application/manifest+json"}


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def send(self, status, body, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com")
        self.end_headers()
        self.wfile.write(body)

    def reply(self, status, data):
        self.send(status, json.dumps(data).encode(), "application/json")

    def serve_file(self, path):
        root, name = (UPLOADS, path[9:]) if path.startswith("/uploads/") else (STATIC, path.lstrip("/") or "index.html")
        target = (root / name).resolve()
        if root.resolve() not in target.parents or not target.is_file() or target.suffix not in TYPES:
            return self.reply(404, {"error": "Not found"})
        self.send(200, target.read_bytes(), TYPES[target.suffix])

    def handle_api(self, method):
        url = urlparse(self.path)
        for verb, pattern, fn in ROUTES:
            match = re.fullmatch(pattern, url.path)
            if verb == method and match:
                break
        else:
            return self.reply(404, {"error": "Not found"})
        con = None
        try:
            body = {}
            if method == "POST":
                if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                    raise ApiError("Send JSON", 415)
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= MAX_BODY:
                    raise ApiError("Request is too large", 413)
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ApiError("Send a JSON object")
            con = connect()
            with con:  # commits on success, rolls back on error
                user = None
                auth = self.headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    user = con.execute(
                        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
                        "WHERE s.token_hash=? AND s.expires>?",
                        (token_hash(auth[7:]), int(time.time()))).fetchone()
                result = fn(con, user, body, match, parse_qs(url.query))
            self.reply(200, result)
        except ApiError as e:
            self.reply(e.status, {"error": str(e)})
        except (ValueError, UnicodeDecodeError):
            self.reply(400, {"error": "Request is not valid"})
        except Exception as e:  # keep details in the server log only
            self.log_error("error: %r", e)
            self.reply(500, {"error": "Something went wrong"})
        finally:
            if con:
                con.close()

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            self.handle_api("GET")
        else:
            self.serve_file(path)

    def do_POST(self):
        self.handle_api("POST")


if __name__ == "__main__":
    init_db()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"Sreemathi Subhikshaa is running at http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
