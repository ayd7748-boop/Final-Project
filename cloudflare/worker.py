"""
worker.py — نقطة دخول الموقع على Cloudflare Workers.

Cloudflare يشغّل Python داخل المتصفح الخاص فيه (Pyodide)، وما فيه ملفات دائمة.
فهنا نربط نفس تطبيق Flask (app.py) بخادم WSGI حق Cloudflare، ونقرأ القوالب
من ملف cf_templates.py (يجهزه build.py) بدل ما نقرأها من مجلد templates.
القاعدة (D1) يربطها storage.py تلقائيًا من أول طلب.
"""
import base64
import os
from datetime import datetime

from flask import Response, abort, request
from jinja2 import DictLoader
from workers import wsgi

import cf_smtp
import mailer
import push
from app import RIYADH, app, run_scheduled_jobs, use_cloudflare_env
from cf_static import STATIC
from cf_templates import TEMPLATES

app.jinja_env.loader = DictLoader(TEMPLATES)        # القوالب من داخل الكود
app.config["SESSION_COOKIE_SECURE"] = True          # Cloudflare دايمًا https


# نفك ترميز الملفات مرة وحدة وقت التحميل (Cloudflare يحفظ هالحالة وقت النشر)، مو مع كل طلب
FILES = {path: (kind, base64.b64decode(data)) for path, (kind, data) in STATIC.items()}
app.config["STATIC_FILES"] = set(FILES)              # عشان صفحة المطورين تعرف أي صور موجودة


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
MAIL_KEYS = ("MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_TO", "VAPID_PRIVATE")


def fetch_post(url, headers):
    """تنبيهات الجوال على Cloudflare: POST فاضي عن طريق fetch حق JavaScript (ما فيه urllib شغّال). يرجع رقم الحالة."""
    from js import Object, fetch
    from pyodide.ffi import run_sync, to_js
    options = to_js({"method": "POST", "headers": headers, "body": ""}, dict_converter=Object.fromEntries)
    return int(run_sync(fetch(url, options)).status)


push.POST = fetch_post


def copy_mail_settings(env):
    """ينسخ إعدادات الإيميل من أسرار Cloudflare إلى os.environ عشان mailer.py يقراها."""
    for key in MAIL_KEYS:
        value = getattr(env, key, None) if env is not None else None
        if value:
            os.environ[key] = str(value)


@app.before_request
def load_cloudflare_secrets():
    """قبل كل طلب: إعدادات الإيميل من Cloudflare (Settings → Variables and Secrets)."""
    copy_mail_settings(request.environ.get("workers.env"))


class Default(wsgi.entrypoint(app)):
    """نفس خادم الموقع، وفوقه scheduled: Cloudflare يناديها كل 5 دقائق (triggers.crons في wrangler.jsonc)."""

    async def scheduled(self, *args):
        """التذكيرات قبل المهام وملخص الصبح بالإيميل. الإعدادات وقاعدة D1 في self.env."""
        copy_mail_settings(self.env)
        use_cloudflare_env(self.env)
        with app.app_context():
            sent = run_scheduled_jobs(datetime.now(RIYADH))
        print(f"[cron] sent {sent} emails")
