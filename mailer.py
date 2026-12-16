"""
mailer.py — يرسل رسائل «تواصل معنا» إلى إيميل الموقع عن طريق Gmail.

الإعداد (في Vercel → Settings → Environment Variables):
    MAIL_USERNAME   إيميل الموقع، مثل studyflow.team@gmail.com
    MAIL_PASSWORD   «App Password» من حساب Google (16 حرفًا)، وليس كلمة مرور الإيميل العادية
    MAIL_TO         (اختياري) الإيميل اللي تنرسل له الرسائل. الافتراضي: نفس MAIL_USERNAME

إذا ما انضبطت هذي المتغيرات، الرسائل تنحفظ في لوحة المشرف بس وما ينرسل إيميل.
وإذا فشل الإرسال لأي سبب، الرسالة تبقى محفوظة والموقع ما يتعطل.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT_SECONDS = 10

# سبب آخر فشل (يظهر في لوحة المشرف عشان نعرف وش المشكلة). ما فيه أي كلمة مرور هنا.
REASONS = {
    "not_configured": "MAIL_USERNAME أو MAIL_PASSWORD ناقص في إعدادات Vercel (أو ما سويتوا Redeploy بعد إضافتها)",
    "auth": "Gmail رفض الدخول: تأكد إن MAIL_PASSWORD هو App Password (16 حرف) وإن التحقق بخطوتين مفعّل",
    "network": "ما قدرنا نوصل لـ Gmail (مشكلة اتصال مؤقتة)",
    "other": "خطأ غير متوقع أثناء الإرسال",
}


def mail_settings():
    """يرجع (المرسل، كلمة المرور، المستلم) أو None إذا ما انضبط الإيميل."""
    username = os.environ.get("MAIL_USERNAME", "").strip()
    password = "".join(os.environ.get("MAIL_PASSWORD", "").split())  # Google يعرضها بمسافات، ونشيل أي سطر زايد
    if not username or not password:
        return None
    return username, password, os.environ.get("MAIL_TO", "").strip() or username


def build_contact_email(message, sender, recipient):
    """يبني الإيميل من رسالة محفوظة (قاموس فيه name, username, email, body, created_at)."""
    who = message.get("name") or message.get("username") or "زائر"
    email = EmailMessage()
    email["Subject"] = f"StudyFlow · رسالة جديدة من {who}"
    email["From"] = formataddr(("StudyFlow", sender))
    email["To"] = recipient
    if message.get("email"):
        email["Reply-To"] = message["email"]  # تضغط «رد» ويروح الرد للمرسل مباشرة
    lines = [
        f"الاسم: {message.get('name') or '—'}",
        f"اسم المستخدم: {('@' + message['username']) if message.get('username') else 'زائر بدون حساب'}",
        f"البريد للرد: {message.get('email') or 'لم يكتب بريدًا'}",
        f"الوقت (UTC): {message.get('created_at', '')}",
        "",
        message.get("body", ""),
    ]
    email.set_content("\n".join(lines))
    return email


def build_alert_email(subject, lines, sender, recipient):
    """إيميل تنبيه قصير للمشرف (مثل: محاولات دخول كثيرة)."""
    email = EmailMessage()
    email["Subject"] = f"⚠️ StudyFlow · {subject}"
    email["From"] = formataddr(("StudyFlow", sender))
    email["To"] = recipient
    email.set_content("\n".join(lines))
    return email


def smtp_send(sender, password, recipient, email):
    """يرسل email عن طريق Gmail بمكتبة smtplib (على الجهاز و Vercel).

    على Cloudflare ما فيه smtplib شغّال، فملف cloudflare/worker.py يبدّل SEND بدالة ثانية بنفس الشكل.
    """
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS, context=context) as smtp:
        smtp.login(sender, password)
        smtp.send_message(email, from_addr=sender, to_addrs=[recipient])


SEND = smtp_send   # طريقة الإرسال المستخدمة (تتبدل على Cloudflare)


def send_contact_email(message):
    """يرسل الرسالة لإيميل الموقع. يرجع True إذا انرسلت، و False إذا ما انضبط الإيميل أو فشل الإرسال.

    سبب الفشل يُحفظ في message["email_error"] (مفتاح من REASONS).
    """
    settings = mail_settings()
    if settings is None:
        message["email_error"] = "not_configured"
        return False
    sender, password, recipient = settings
    try:
        email = build_contact_email(message, sender, recipient)
        SEND(sender, password, recipient, email)
        message["email_error"] = ""
        return True
    except smtplib.SMTPAuthenticationError as error:
        message["email_error"] = "auth"
        print(f"[mailer] Gmail رفض الدخول: {error.smtp_code}")  # يظهر في Logs على Vercel
    except (smtplib.SMTPException, OSError) as error:
        message["email_error"] = "network" if isinstance(error, OSError) else "other"
        print(f"[mailer] ما انرسل الإيميل: {type(error).__name__}")
    except Exception as error:  # أي خطأ ثاني (مثل انقطاع الاتصال على Cloudflare)
        message["email_error"] = "other"
        print(f"[mailer] ما انرسل الإيميل: {type(error).__name__}")
    return False


def send_email(recipient, subject, lines):
    """يرسل إيميل نصي لأي مستخدم من إيميل الموقع. يرجع True إذا انرسل. ما يرفع أخطاء أبد."""
    settings = mail_settings()
    if settings is None or not recipient:
        return False
    sender, password, _site = settings
    email = EmailMessage()
    email["Subject"] = f"StudyFlow · {subject}"
    email["From"] = formataddr(("StudyFlow", sender))
    email["To"] = recipient
    email.set_content("\n".join(lines))
    try:
        SEND(sender, password, recipient, email)
        return True
    except Exception as error:
        print(f"[mailer] ما انرسل الإيميل للمستخدم: {type(error).__name__}")
        return False


def send_alert_email(subject, lines):
    """يرسل تنبيه لإيميل الموقع. يرجع True إذا انرسل. ما يرفع أخطاء أبد (التنبيه ما يوقف الموقع)."""
    settings = mail_settings()
    if settings is None:
        return False
    sender, password, recipient = settings
    try:
        SEND(sender, password, recipient, build_alert_email(subject, lines, sender, recipient))
        return True
    except Exception as error:
        print(f"[mailer] ما انرسل التنبيه: {type(error).__name__}")
        return False
