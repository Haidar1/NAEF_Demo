"""Password hashing (PBKDF2-HMAC-SHA256) and signed expiring tokens (HMAC-SHA256). No external dependencies."""
import base64, hashlib, hmac, json, os, secrets, time

def hash_password(pw, iters=240_000):
    salt = secrets.token_hex(16); h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), iters).hex()
    return f"pbkdf2${iters}${salt}${h}"

def verify_password(pw, stored):
    try: _, it, salt, h = stored.split("$")
    except ValueError: return False
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it)).hex(), h)

def secret_key(path):
    k = os.environ.get("NAEF_SECRET_KEY")
    if k: return k.encode()
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600); os.write(fd, secrets.token_hex(32).encode()); os.close(fd)
    return open(path, "rb").read()

def make_token(key, user, role, ttl=8 * 3600):
    body = base64.urlsafe_b64encode(json.dumps({"u": user, "r": role, "exp": time.time() + ttl}).encode()).decode()
    return body + "." + hmac.new(key, body.encode(), hashlib.sha256).hexdigest()

def read_token(key, tok):
    try:
        body, sig = tok.split(".")
        if not hmac.compare_digest(hmac.new(key, body.encode(), hashlib.sha256).hexdigest(), sig): return None
        d = json.loads(base64.urlsafe_b64decode(body))
        return d if d["exp"] > time.time() else None
    except Exception:
        return None
