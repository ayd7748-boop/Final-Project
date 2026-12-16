"""
push.py — تنبيهات على الجوال نفسه (Web Push) بدون أي مكتبة خارجية.

الفكرة:
1. المتصفح يعطينا «اشتراك» (رابط endpoint عند Google أو Apple أو Mozilla).
2. لما نبي ننبه المستخدم، نرسل طلب POST فاضي لهالرابط، ومعه توقيع VAPID يثبت إنه من موقعنا.
3. الـ service worker (static/js/sw.js) يصحى، ويسأل موقعنا «وش التنبيه؟» (/push/pending)، ويعرضه.

ما نرسل محتوى داخل الـ push نفسه، فما نحتاج تشفير الرسالة، بس التوقيع (ECDSA P-256 + SHA-256).
التوقيع مكتوب هنا بـ Python عادي عشان يشتغل على الجهاز و Cloudflare بنفس الكود.
"""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

# منحنى P-256 (من معيار NIST): y² = x³ - 3x + b  (mod P)
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)

# خدمات الـ push المعروفة بس (حتى ما يقدر أحد يخلي موقعنا يرسل طلبات لأي مكان)
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.apple.com",
              "notify.windows.com")


def b64url(data):
    """bytes إلى نص base64url بدون = (الشكل اللي يستخدمه Web Push)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64url(text):
    """عكس b64url. يرفع ValueError إذا النص غلط."""
    text = (text or "").strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ---------- حساب النقاط على المنحنى (إحداثيات Jacobian عشان نتجنب القسمة) ----------
def _double(point):
    """ضعف النقطة: 2·P."""
    x, y, z = point
    if y == 0:
        return (0, 0, 0)
    yy = y * y % P
    s = 4 * x * yy % P
    zz = z * z % P
    m = 3 * (x - zz) * (x + zz) % P            # لأن a = -3
    nx = (m * m - 2 * s) % P
    ny = (m * (s - nx) - 8 * yy * yy) % P
    return (nx, ny, 2 * y * z % P)


def _add(p1, p2):
    """جمع نقطتين: P1 + P2."""
    if p1[2] == 0:
        return p2
    if p2[2] == 0:
        return p1
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    z1z1, z2z2 = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2z2 % P, x2 * z1z1 % P
    s1, s2 = y1 * z2 * z2z2 % P, y2 * z1 * z1z1 % P
    if u1 == u2:
        return _double(p1) if s1 == s2 else (0, 0, 0)
    h, r = (u2 - u1) % P, (s2 - s1) % P
    hh = h * h % P
    hhh = h * hh % P
    v = u1 * hh % P
    nx = (r * r - hhh - 2 * v) % P
    ny = (r * (v - nx) - s1 * hhh) % P
    return (nx, ny, h * z1 * z2 % P)


def multiply(k, point=G):
    """k·النقطة (ضرب عدد في نقطة). يرجع (x, y) عادية."""
    result, addend = (0, 0, 0), (point[0], point[1], 1)
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _double(addend)
        k >>= 1
    x, y, z = result
    if z == 0:
        raise ValueError("نقطة اللانهاية")
    zinv = pow(z, -1, P)
    return (x * zinv * zinv % P, y * zinv * zinv * zinv % P)


def on_curve(point):
    """هل النقطة على المنحنى؟ (للاختبار)."""
    x, y = point
    return (y * y - (x * x * x - 3 * x + B)) % P == 0


# ---------- المفاتيح والتوقيع ----------
def generate_private_key():
    """مفتاح خاص جديد (رقم عشوائي) كنص base64url. نستخدمه مرة وحدة وقت الإعداد."""
    return b64url((secrets.randbelow(N - 1) + 1).to_bytes(32, "big"))


def public_key(private_b64):
    """المفتاح العام (65 بايت: 04 + x + y) كنص base64url. هذا اللي يعرفه المتصفح."""
    d = int.from_bytes(unb64url(private_b64), "big")
    if not 0 < d < N:
        raise ValueError("مفتاح خاص غلط")
    x, y = multiply(d)
    return b64url(b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big"))


def sign(message, private_b64):
    """توقيع ECDSA P-256 + SHA-256. يرجع 64 بايت (r ثم s) مثل ما يطلب JWT."""
    d = int.from_bytes(unb64url(private_b64), "big")
    z = int.from_bytes(hashlib.sha256(message).digest(), "big")
    while True:
        k = secrets.randbelow(N - 1) + 1
        r = multiply(k)[0] % N
        if r == 0:
            continue
        s = pow(k, -1, N) * (z + r * d) % N
        if s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def vapid_token(endpoint, private_b64, contact, now=None):
    """رمز JWT موقّع يقول لخدمة الـ push: «هذا الطلب من موقع StudyFlow» (يصلح 12 ساعة)."""
    parts = urlsplit(endpoint)
    header = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": contact}
    body = b64url(json.dumps(claims, separators=(",", ":")).encode())
    unsigned = f"{header}.{body}".encode("ascii")
    return f"{header}.{body}.{b64url(sign(unsigned, private_b64))}"


# ---------- الإرسال ----------
def allowed_endpoint(endpoint):
    """هل رابط الاشتراك https ومن خدمة push معروفة؟"""
    try:
        parts = urlsplit(endpoint or "")
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and len(endpoint) <= 800
            and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS))


def private_key():
    """المفتاح الخاص من الإعدادات (VAPID_PRIVATE)، أو "" إذا التنبيهات مو مفعّلة."""
    return os.environ.get("VAPID_PRIVATE", "").strip()


_public_cache = {}


def site_public_key():
    """المفتاح العام للموقع (يحسبه مرة وحدة ويحفظه)، أو "" إذا ما فيه مفتاح."""
    key = private_key()
    if not key:
        return ""
    if key not in _public_cache:
        try:
            _public_cache[key] = public_key(key)
        except ValueError:
            _public_cache[key] = ""
    return _public_cache[key]


def urllib_post(url, headers):
    """يرسل POST فاضي ويرجع رقم الحالة (201 = تمام، 404/410 = الاشتراك انتهى)."""
    request = urllib.request.Request(url, data=b"", headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


POST = urllib_post   # على Cloudflare يتبدل بـ fetch (cloudflare/worker.py)


def send(endpoint, contact):
    """ينبّه اشتراك واحد. يرجع رقم الحالة، أو 0 إذا ما انرسل (بدون مفتاح أو رابط غلط أو خطأ شبكة)."""
    key = private_key()
    if not key or not allowed_endpoint(endpoint):
        return 0
    headers = {
        "Authorization": f"vapid t={vapid_token(endpoint, key, contact)}, k={site_public_key()}",
        "TTL": "3600", "Urgency": "high", "Content-Length": "0",
    }
    try:
        return POST(endpoint, headers)
    except Exception as error:  # الشبكة: ما نخلي الموقع يطيح
        print(f"[push] ما انرسل: {type(error).__name__}")
        return 0
