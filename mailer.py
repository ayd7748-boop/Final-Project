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


def mail_settings():
    """يرجع (المرسل، كلمة المرور، المستلم) أو None إذا ما انضبط الإيميل."""
    username = os.environ.get("MAIL_USERNAME", "").strip()
    password = os.environ.get("MAIL_PASSWORD", "").replace(" ", "")  # Google يعرضها بمسافات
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


def send_contact_email(message):
    """يرسل الرسالة لإيميل الموقع. يرجع True إذا انرسلت، و False إذا ما انضبط الإيميل أو فشل الإرسال."""
    settings = mail_settings()
    if settings is None:
        return False
    sender, password, recipient = settings
    try:
        email = build_contact_email(message, sender, recipient)
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS, context=context) as smtp:
            smtp.login(sender, password)
            smtp.send_message(email)
        return True
    except (smtplib.SMTPException, OSError) as error:
        print(f"[mailer] ما انرسل الإيميل: {type(error).__name__}")  # يظهر في Logs على Vercel
        return False
