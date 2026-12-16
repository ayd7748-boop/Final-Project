"""
passwords.py — تشفير كلمات المرور (تحويلها لبصمة ما ترجع).

نستخدم PBKDF2-HMAC-SHA256: نخلط كلمة المرور مع «ملح» عشوائي، ونكرر التشفير آلاف المرات،
فيصير تخمينها بطيء جدًا. والبصمة تنحفظ بنفس صيغة مكتبة werkzeug:
    pbkdf2:sha256:30000$<الملح>$<البصمة>

ليش ملف خاص؟ لأن Python في Cloudflare Workers ما فيه hashlib.scrypt ولا (غالبًا) hashlib.pbkdf2_hmac.
فإذا الدالة الجاهزة موجودة نستخدمها (أسرع)، وإلا نحسبها بـ Python عادي، والنتيجة نفسها بالضبط.
"""
import hashlib
import hmac
import secrets

from werkzeug.security import check_password_hash as werkzeug_check

ITERATIONS = 30000      # عدد مرات التكرار: كل ما زاد صار أصعب للتخمين وأبطأ شوي


def pbkdf2_sha256(password, salt, iterations):
    """بصمة PBKDF2-HMAC-SHA256 (32 بايت) لكلمة المرور password مع الملح salt (كلها bytes).

    إذا hashlib.pbkdf2_hmac موجودة نستخدمها، وإلا نحسبها خطوة خطوة (نفس المعادلة الرسمية RFC 8018).
    """
    if iterations < 1:
        raise ValueError("iterations لازم يكون 1 أو أكثر")
    if hasattr(hashlib, "pbkdf2_hmac"):
        return hashlib.pbkdf2_hmac("sha256", password, salt, iterations)
    key = hashlib.sha256(password).digest() if len(password) > 64 else password
    key = key.ljust(64, b"\0")
    inner = hashlib.sha256(bytes(b ^ 0x36 for b in key))
    outer = hashlib.sha256(bytes(b ^ 0x5C for b in key))

    def prf(message):
        """HMAC-SHA256 بمفتاح كلمة المرور (نسخ الحالة الجاهزة أسرع من البدء كل مرة)."""
        i = inner.copy()
        i.update(message)
        o = outer.copy()
        o.update(i.digest())
        return o.digest()

    block = prf(salt + b"\x00\x00\x00\x01")
    result = int.from_bytes(block, "big")
    for _ in range(iterations - 1):
        block = prf(block)
        result ^= int.from_bytes(block, "big")
    return result.to_bytes(32, "big")


def hash_password(password, iterations=ITERATIONS):
    """يرجع بصمة كلمة المرور بصيغة werkzeug: pbkdf2:sha256:<التكرار>$<الملح>$<البصمة>."""
    salt = secrets.token_hex(16)
    digest = pbkdf2_sha256(password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2:sha256:{iterations}${salt}${digest.hex()}"


def check_password(stored, password):
    """هل password هي نفس كلمة المرور اللي بصمتها stored؟

    يقبل بصمات pbkdf2 (من هذا الملف أو من werkzeug)، وبصمات scrypt القديمة إذا كان scrypt متوفر.
    أي بصمة غلط أو ناقصة ترجع False بدون خطأ.
    """
    try:
        method, salt, expected = stored.split("$", 2)
    except (AttributeError, ValueError):
        return False
    parts = method.split(":")
    if parts[:2] == ["pbkdf2", "sha256"]:
        try:
            iterations = int(parts[2]) if len(parts) > 2 else 600000
            digest = pbkdf2_sha256(password.encode("utf-8"), salt.encode("utf-8"), iterations)
        except ValueError:
            return False
        return hmac.compare_digest(digest.hex(), expected)
    if parts[0] == "scrypt" and hasattr(hashlib, "scrypt"):
        return werkzeug_check(stored, password)
    return False
