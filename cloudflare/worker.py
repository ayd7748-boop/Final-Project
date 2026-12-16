"""
worker.py — نقطة دخول الموقع على Cloudflare Workers.

Cloudflare يشغّل Python داخل المتصفح الخاص فيه (Pyodide)، وما فيه ملفات دائمة.
فهنا نربط نفس تطبيق Flask (app.py) بخادم WSGI حق Cloudflare، ونقرأ القوالب
من ملف cf_templates.py (يجهزه build.py) بدل ما نقرأها من مجلد templates.
القاعدة (D1) يربطها storage.py تلقائيًا من أول طلب.
"""
import base64
import os

from flask import Response, abort, request
from jinja2 import DictLoader
from workers import wsgi

import cf_smtp
import mailer
from app import app
from cf_static import STATIC
from cf_templates import TEMPLATES

app.jinja_env.loader = DictLoader(TEMPLATES)        # القوالب من داخل الكود
app.config["SESSION_COOKIE_SECURE"] = True          # Cloudflare دايمًا https


# نفك ترميز الملفات مرة وحدة وقت التحميل (Cloudflare يحفظ هالحالة وقت النشر)، مو مع كل طلب
FILES = {path: (kind, base64.b64decode(data)) for path, (kind, data) in STATIC.items()}


def serve_static(filename):
    """يرجع ملف من static (CSS أو JavaScript أو صورة) من داخل cf_static.py، أو 404."""
    found = FILES.get(filename)
    if found is None:
        abort(404)
    kind, data = found
    return Response(data, content_type=kind,
                    headers={"Cache-Control": "public, max-age=3600"})


app.view_functions["static"] = serve_static          # بدل قراءة الملفات من القرص

# الإيميل: نرسل عن طريق socket حق Cloudflare بدل smtplib
mailer.SEND = cf_smtp.send
MAIL_KEYS = ("MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_TO")


@app.before_request
def load_cloudflare_secrets():
    """ينسخ إعدادات الإيميل من أسرار Cloudflare (Settings → Variables and Secrets) إلى os.environ،
    عشان mailer.py يقراها بنفس الطريقة اللي على الجهاز و Vercel."""
    env = request.environ.get("workers.env")
    for key in MAIL_KEYS:
        value = getattr(env, key, None) if env is not None else None
        if value:
            os.environ[key] = str(value)

Default = wsgi.entrypoint(app)
