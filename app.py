"""
app.py — تطبيق StudyFlow الحقيقي (Flask).

الصفحات:
  /register , /login           إنشاء حساب وتسجيل دخول
  /                            لوحة التحكم
  /subjects                    التصنيفات (مع المجموعات والفرز)
  /tasks                       المهام
  /history                     السجل: نشاطك + المهام المنجزة
  /schedule                    جدول الأسبوع: المهام حسب اليوم والساعة
  /focus                       مؤقت التركيز (بومودورو) وسجل جلسات التركيز
  /lang/<ar|en>                تغيير لغة الموقع
  /guide , /developers , /contact   دليل الاستخدام، المطورون، تواصل معنا
  /admin/<ADMIN_TOKEN>         صفحة سرية: كل السجلات + إحصائيات (الرابط + حساب المشرف)

التشغيل على الجهاز:
    pip install -r requirements.txt
    python app.py
البيانات تُحفظ في ملفات CSV داخل data/ على الجهاز، وعلى Cloudflare في قاعدة D1 (انظر storage.py).
"""
import contextlib
import csv
import hashlib
import io
import json
import os
import re
import secrets
import urllib.parse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import (
    Flask, Response, abort, flash, g, has_request_context, jsonify, redirect, render_template, request, session,
    url_for,
)
from flask.sessions import SecureCookieSessionInterface

import assistant as helper
import push
from i18n import LANGS, _, count_label, current_lang, day_label, month_name, pick_lang, time_label, weekday_name
from passwords import check_password, hash_password
from mailer import REASONS as MAIL_REASONS, mail_settings, send_alert_email, send_contact_email, send_email
from storage import open_store

# ---------- الإعدادات ----------
RIYADH = timezone(timedelta(hours=3))
PRIORITIES = ("high", "medium", "low")
REPEATS = {"daily": 1, "weekly": 7}   # التكرار وكم يوم بين كل مرة
DEFAULT_COLOR = "#3B5BDB"
DEFAULT_GROUP = "عام"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_؀-ۿ]{3,20}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
FOCUS_MINUTES = (1, 180)          # أقل وأكثر مدة لجلسة تركيز واحدة
SITE_URL = "https://studyflow.studyflow-team.workers.dev"   # الموقع الرسمي (Cloudflare)
THEMES = ("light", "dark")
REMIND_MINUTES = 15               # التنبيه قبل موعد المهمة بكم دقيقة
CODE_MINUTES = 15                 # رمز التحقق من الإيميل يصلح كم دقيقة
RESET_MINUTES = 30                # رابط استرجاع كلمة المرور يصلح كم دقيقة
CODE_TRIES = 5                    # كم مرة تقدر تكتب الرمز غلط
RESEND_SECONDS = 60               # أقل وقت بين إرسال رمزين
SUMMARY_HOUR = 7                  # ملخص الصبح الساعة 7 بتوقيت الرياض
WEEKLY_DAY, WEEKLY_HOUR = 4, 9    # التقرير الأسبوعي: الجمعة (4) الساعة 9 الصبح
GROUP_MAX_MEMBERS = 30            # أكبر عدد أعضاء في مجموعة الدراسة
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # رموز الدعوة (بدون O/0 و I/1 عشان ما تلخبط)
MAX_ATTEMPTS = 5                  # عدد محاولات الدخول الغلط المسموحة...
BLOCK_MINUTES = 10                # ...خلال هالمدة، وبعدها يتقفل الدخول نفس المدة
SCHEDULE_HOURS = (6, 24)          # ساعات جدول الأسبوع: من 6 الصبح إلى 12 بالليل

# وصف كل نوع حدث في السجل: (النص، نوع الأيقونة)
ACTIONS = {
    "register": ("أنشأ حسابًا", "user"),
    "login": ("سجّل دخوله", "user"),
    "login_failed": ("محاولة دخول فاشلة", "warn"),
    "admin_login": ("دخل لوحة المشرف", "user"),
    "admin_login_failed": ("محاولة دخول فاشلة للوحة المشرف", "warn"),
    "logout": ("سجّل خروجه", "user"),
    "add_subject": ("أضاف تصنيفًا", "add"),
    "delete_subject": ("حذف تصنيفًا", "delete"),
    "move_subject": ("غيّر مجموعة تصنيف", "edit"),
    "add_task": ("أضاف مهمة", "add"),
    "complete_task": ("أنجز مهمة", "done"),
    "reopen_task": ("أعاد فتح مهمة", "edit"),
    "delete_task": ("حذف مهمة", "delete"),
    "contact": ("أرسل رسالة تواصل", "mail"),
    "focus": ("أنهى جلسة تركيز", "done"),
    "assistant_plan": ("طبّق خطة المساعد", "edit"),
    "edit_task": ("عدّل مهمة", "edit"),
    "edit_subject": ("عدّل تصنيفًا", "edit"),
    "change_password": ("غيّر كلمة المرور", "user"),
    "delete_account": ("حذف حسابه", "delete"),
    "login_blocked": ("قفل الدخول بسبب محاولات كثيرة", "warn"),
    "admin_blocked": ("قفل دخول المشرف بسبب محاولات كثيرة", "warn"),
    "verify_email": ("أكّد إيميله", "user"),
    "change_email": ("غيّر إيميله", "user"),
    "forgot_password": ("طلب استرجاع كلمة المرور", "mail"),
    "reset_password": ("غيّر كلمة المرور من رابط الإيميل", "user"),
    "create_group": ("أنشأ مجموعة دراسة", "add"),
    "join_group": ("انضم لمجموعة دراسة", "user"),
    "leave_group": ("طلع من مجموعة دراسة", "user"),
    "delete_group": ("حذف مجموعة دراسة", "delete"),
    "group_task": ("أضاف مهمة لمجموعة", "add"),
    "admin_disable_user": ("المشرف أوقف حساب", "warn"),
    "admin_enable_user": ("المشرف رجّع حساب", "user"),
    "admin_delete_user": ("المشرف حذف حساب", "delete"),
    "admin_create_user": ("المشرف أنشأ حساب", "add"),
    "admin_reset_user": ("المشرف عطى كلمة مرور مؤقتة", "warn"),
    "admin_verify_user": ("المشرف أكّد إيميل حساب", "user"),
    "admin_make_admin_user": ("المشرف عطى صلاحية مشرف", "warn"),
    "admin_remove_admin_user": ("المشرف سحب صلاحية مشرف", "warn"),
}

# نفس الأحداث بصيغة المتكلم لصفحة "السجل" الخاصة بالمستخدم
MY_ACTIONS = {
    "register": "أنشأت حسابك", "login": "سجّلت الدخول", "login_failed": "محاولة دخول فاشلة لحسابك",
    "logout": "سجّلت الخروج", "add_subject": "أضفت تصنيف", "delete_subject": "حذفت تصنيف",
    "move_subject": "نقلت تصنيف", "add_task": "أضفت مهمة", "complete_task": "أنجزت مهمة",
    "reopen_task": "أعدت فتح مهمة", "delete_task": "حذفت مهمة", "contact": "أرسلت رسالة",
    "focus": "أنهيت جلسة تركيز", "assistant_plan": "طبّقت خطة المساعد على جدولك",
    "edit_task": "عدّلت مهمة", "edit_subject": "عدّلت تصنيف",
    "change_password": "غيّرت كلمة المرور", "verify_email": "أكّدت إيميلك", "change_email": "غيّرت إيميلك",
    "forgot_password": "طلبت رابط استرجاع كلمة المرور", "reset_password": "غيّرت كلمة المرور من رابط الإيميل",
    "create_group": "أنشأت مجموعة دراسة", "join_group": "انضميت لمجموعة دراسة", "leave_group": "طلعت من مجموعة دراسة",
    "delete_group": "حذفت مجموعة دراسة", "group_task": "أضفت مهمة لمجموعة",
}


_store = None


def store():
    """قاعدة البيانات تُفتح مرة واحدة عند أول استخدام.

    على Cloudflare، ربط القاعدة (D1) يوصل مع الطلب نفسه في request.environ["workers.env"]،
    فلازم ننتظر أول طلب قبل ما نفتحها (ما نفتحها وقت تحميل الملف).
    """
    global _store
    if _store is None:
        cloudflare_env = request.environ.get("workers.env") if has_request_context() else None
        _store = open_store(cloudflare_env)
    return _store


def secret_key():
    """مفتاح تشفير الجلسات (يمنع أي أحد من تزوير تسجيل الدخول).

    - إذا وُجد SECRET_KEY في الإعدادات نستخدمه.
    - وإلا نولّد مفتاحًا عشوائيًا مرة واحدة ونحفظه مع البيانات (CSV أو قاعدة Neon).
    """
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    saved = store().all("settings", key="secret_key")
    if saved:
        return saved[0]["value"]
    value = secrets.token_hex(32)
    store().add("settings", {"key": "secret_key", "value": value})
    return value


class LazyKeySessions(SecureCookieSessionInterface):
    """مفتاح الجلسات يتجهز مع أول طلب (مو وقت تحميل الملف)، لأن القاعدة على Cloudflare
    ما تكون جاهزة إلا داخل الطلب. على الجهاز و Vercel ما يتغير شي."""

    def open_session(self, app, request):
        """يجهز المفتاح إذا ما كان موجود، ثم يفتح الجلسة بالطريقة العادية."""
        if not app.secret_key:
            app.secret_key = secret_key()
        return super().open_session(app, request)


app = Flask(__name__)
app.session_interface = LazyKeySessions()
app.config.update(
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")),
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
app.jinja_env.globals.update(_=_, count_label=count_label, day_label=day_label, time_label=time_label,
                             weekday_name=weekday_name, month_name=month_name, LANGS=LANGS)

# نصوص يحتاجها main.js، تُرسل له مترجمة داخل الصفحة
JS_STRINGS = [
    "اليوم", "غدًا", "أمس", "متأخرة: ", "{done} من {total} مكتملة", "، المعروض {shown}",
    "هل أنت متأكد من الحذف؟", "تم النسخ ✓", "انسخ الملخص:",
    "تركيز", "استراحة قصيرة", "استراحة طويلة", "ابدأ", "إيقاف مؤقت", "كمّل",
    "انتهت جلسة التركيز! خذ استراحة.", "انتهت الاستراحة. يلا نركز!", "تم حفظ الجلسة: {minutes} دقيقة",
    "ما قدرنا نحفظ الجلسة. تأكد من الإنترنت.", "دقيقة", "StudyFlow · تركيز",
    "المساعد يكتب…", "ما قدرت أرد الحين. حاول مرة ثانية.",
    "⏰ «{title}» تبدأ الساعة {time} (بعد {min} دقيقة)",
    "على الآيفون: اضغط زر المشاركة ثم «إضافة إلى الشاشة الرئيسية».",
    "🔔 فعّلنا التنبيهات على هالجهاز.", "ما قدرنا نفعّل التنبيهات. تأكد إنك سمحت لها من إعدادات المتصفح.",
    "على الآيفون: ثبّت التطبيق أول (مشاركة ← إضافة إلى الشاشة الرئيسية)، وبعدين فعّل التنبيهات منه.",
    "أرسلنا تنبيه تجربة ✓", "ما وصل التنبيه. فعّل التنبيهات على هالجهاز أول.", "انتظر شوي وجرب مرة ثانية.",
    "🏅 شارة جديدة: {name}", "التنبيهات مفعّلة على هالجهاز ✓",
]


@app.context_processor
def inject_language():
    """يرسل للقوالب لغة الصفحة واتجاهها والنصوص المترجمة لـ JavaScript. يرجع قاموسًا."""
    lang = current_lang()
    theme = request.cookies.get("theme") if has_request_context() else None
    return {"lang": lang, "dir": LANGS[lang]["dir"], "other_lang": "en" if lang == "ar" else "ar",
            "js_strings": {text: _(text) for text in JS_STRINGS}, "theme": theme if theme in THEMES else "",
            "push_key": push.site_public_key(), "is_admin": is_admin() if has_request_context() else False,
            "ai_questions": helper.suggested_questions(guest=not assistant_member()) if has_request_context() else []}


def clock_label(hhmm):
    """«14:30» -> «2:30 م» / "2:30 PM"، أو نص فارغ إذا الوقت غلط."""
    if not TIME_RE.match(hhmm or ""):
        return ""
    return time_label(datetime.strptime(hhmm, "%H:%M"))


app.jinja_env.globals.update(clock_label=clock_label, clock=helper.clock, hhmm=helper.hhmm)


def group_label(name):
    """اسم المجموعة للعرض: «عام» الافتراضية تُترجم، والباقي كما كتبه المستخدم."""
    return _(DEFAULT_GROUP) if name == DEFAULT_GROUP else name


app.jinja_env.filters["group_label"] = group_label



# ---------- دوال صغيرة قابلة للاختبار ----------
def now_iso():
    """الوقت الحالي بتوقيت UTC بصيغة ISO، مثل 2026-12-15T12:30:00+00:00."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def to_local(iso_text):
    """يحوّل وقتًا محفوظًا (ISO) إلى توقيت الرياض. يرجع None إذا كان النص غير صالح."""
    try:
        return datetime.fromisoformat(iso_text).astimezone(RIYADH)
    except (TypeError, ValueError):
        return None


def local_today():
    """تاريخ اليوم بتوقيت الرياض."""
    return datetime.now(RIYADH).date()


def validate_username(name):
    """يرجع رسالة خطأ إذا كان اسم المستخدم غير صالح، أو None إذا كان سليمًا.

    المسموح: 3 إلى 20 حرفًا (عربي أو إنجليزي) أو أرقام أو _ ، بدون مسافات.
    """
    if not name:
        return _("اكتب اسم المستخدم.")
    if not USERNAME_RE.match(name):
        return _("اسم المستخدم من 3 إلى 20 حرفًا: حروف أو أرقام أو _ بدون مسافات.")
    return None


def validate_email(email):
    """يرجع رسالة خطأ إذا الإيميل فاضي أو شكله غلط، أو None إذا سليم."""
    if not email:
        return _("اكتب إيميلك.")
    if not clean_email(email):
        return _("الإيميل غير صحيح. مثال: name@gmail.com")
    return None


def email_taken(email, except_id=None):
    """هل الإيميل مستخدم في حساب ثاني؟ (بدون فرق بين الحروف الكبيرة والصغيرة)."""
    email = (email or "").strip().lower()
    return any(u["email"].lower() == email and u["id"] != except_id for u in store().all("users") if u["email"])


def validate_password(password, confirm=None):
    """يرجع رسالة خطأ إذا كانت كلمة المرور ضعيفة أو غير متطابقة، أو None."""
    if len(password) < 6:
        return _("كلمة المرور 6 أحرف على الأقل.")
    if len(password) > 128:
        return _("كلمة المرور طويلة جدًا.")
    if confirm is not None and password != confirm:
        return _("كلمتا المرور غير متطابقتين.")
    return None


def clean_color(value):
    """يرجع اللون إذا كان بصيغة #RRGGBB، وإلا اللون الافتراضي."""
    return value if value and COLOR_RE.match(value) else DEFAULT_COLOR


def clean_priority(value):
    """يرجع الأولوية إذا كانت high أو medium أو low، وإلا medium."""
    return value if value in PRIORITIES else "medium"


def clean_date(value):
    """يرجع التاريخ بصيغة YYYY-MM-DD إذا كان صحيحًا، وإلا نصًا فارغًا."""
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return ""


def clean_time(value):
    """يرجع الوقت بصيغة HH:MM (24 ساعة) إذا كان صحيحًا، وإلا نصًا فارغًا."""
    value = (value or "").strip()[:5]
    return value if TIME_RE.match(value) else ""


def clean_duration(value):
    """مدة المهمة بالدقائق: من 5 إلى 600، أو 0 إذا كانت فارغة أو غلط."""
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return 0
    if minutes <= 0:
        return 0
    return max(5, min(600, minutes))


def clean_repeat(value):
    """يرجع "daily" أو "weekly" إذا كان صحيحًا، وإلا نص فارغ (بدون تكرار)."""
    return value if value in REPEATS else ""


def next_due(due_date, repeat):
    """تاريخ المرة الجاية لمهمة متكررة: «2026-12-15» + أسبوع = «2026-12-22». يرجع "" إذا ما فيه تكرار أو تاريخ."""
    if repeat not in REPEATS or not clean_date(due_date):
        return ""
    return (date.fromisoformat(due_date) + timedelta(days=REPEATS[repeat])).isoformat()


def task_fields(form, subject_names):
    """يقرا حقول نموذج المهمة (إضافة أو تعديل) وينظفها.

    يرجع (القاموس، None) إذا كل شي صحيح، أو (None، رسالة الخطأ) إذا العنوان فاضي أو التصنيف مو موجود.
    """
    title = " ".join(form.get("title", "").split())[:120]
    subject = form.get("subject", "").strip()
    if not title or subject not in subject_names:
        return None, _("اكتب عنوان المهمة واختر التصنيف.")
    due_date = clean_date(form.get("due_date"))
    due_time = clean_time(form.get("due_time")) if due_date else ""
    return {
        "title": title, "subject": subject, "due_date": due_date, "due_time": due_time,
        "duration": clean_duration(form.get("duration")) if due_time else 0,
        "priority": clean_priority(form.get("priority")),
        "repeat": clean_repeat(form.get("repeat")) if due_date else "",
    }, None


def clean_email(value):
    """بريد إلكتروني بشكل صحيح تقريبيًا، أو نص فارغ."""
    value = (value or "").strip()[:120]
    return value if EMAIL_RE.match(value) else ""


def clean_focus_minutes(value):
    """مدة جلسة التركيز بالدقائق (1 إلى 180)، أو None إذا كانت غلط."""
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return None
    low, high = FOCUS_MINUTES
    return minutes if low <= minutes <= high else None


def task_sort_key(task):
    """ترتيب المهام: الأقرب تاريخًا ثم الأبكر وقتًا، والمهام بدون تاريخ آخرها."""
    return (task["due_date"] or "9999-99-99", task.get("due_time") or "99:99")


def week_start(day):
    """أول يوم في الأسبوع (الأحد) للتاريخ day."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def minutes_of(hhmm):
    """«14:30» -> 870 دقيقة من بداية اليوم."""
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def clean_group(value):
    """اسم المجموعة بعد تنظيفه (40 حرفًا كحد أقصى)، أو «عام» إذا كان فارغًا."""
    value = " ".join((value or "").split())[:40]
    return value or DEFAULT_GROUP


def percent(done, total):
    """نسبة الإنجاز كعدد صحيح من 0 إلى 100."""
    if total <= 0:
        return 0
    return round(done * 100 / total)


SORTS = {  # النص يُترجم عند العرض
    "name": "الاسم",
    "progress": "الأعلى إنجازًا",
    "least": "الأقل إنجازًا",
    "newest": "الأحدث",
}


def sort_subjects(subjects, how):
    """يرتب التصنيفات حسب how (أحد مفاتيح SORTS) ويرجع قائمة جديدة."""
    if how == "progress":
        return sorted(subjects, key=lambda s: (-s["percent"], s["name"]))
    if how == "least":
        return sorted(subjects, key=lambda s: (s["percent"], s["name"]))
    if how == "newest":
        return sorted(subjects, key=lambda s: -s["id"])
    return sorted(subjects, key=lambda s: s["name"])


def group_subjects(subjects):
    """يجمع التصنيفات تحت مجموعاتها: [(اسم المجموعة، [تصنيفات])] مرتبة أبجديًا و«عام» آخرها."""
    groups = {}
    for s in subjects:
        groups.setdefault(s["group"] or DEFAULT_GROUP, []).append(s)
    names = sorted(groups, key=lambda name: (name == DEFAULT_GROUP, name))
    return [(name, groups[name]) for name in names]


# day_label و time_label في i18n.py (تدعم اللغتين)


def group_by_day(items, today):
    """يجمع عناصر لها local (وقت محلي) حسب اليوم، الأحدث أولًا: [(عنوان اليوم، [عناصر])]."""
    days = {}
    for item in items:
        days.setdefault(item["local"].date(), []).append(item)
    return [(day_label(d, today), days[d]) for d in sorted(days, reverse=True)]


def daily_counts(moments, today, days=14, weights=None):
    """عدد الأحداث في كل يوم من آخر days يوم (الأقدم أولًا) لرسم الأعمدة.

    weights (اختياري): وزن كل حدث بدل 1، مثل عدد دقائق جلسة التركيز.
    """
    counts = Counter()
    for i, m in enumerate(moments):
        counts[m.date()] += weights[i] if weights else 1
    result = []
    for back in range(days - 1, -1, -1):
        d = today - timedelta(days=back)
        result.append({"day": d, "label": str(d.day), "full": day_label(d, today), "count": counts.get(d, 0)})
    top = max((r["count"] for r in result), default=0)
    for r in result:
        r["height"] = percent(r["count"], top)
    return result


def longest_streak(days):
    """أطول عدد أيام متتالية فيها إنجاز (في أي وقت، مو بس الحين). days = مجموعة تواريخ."""
    best = 0
    for day in days:
        if day - timedelta(days=1) in days:      # مو بداية سلسلة
            continue
        length = 1
        while day + timedelta(days=length) in days:
            length += 1
        best = max(best, length)
    return best


def streak(days_with_activity, today):
    """عدد الأيام المتتالية التي فيها إنجاز، تنتهي اليوم أو أمس."""
    day = today if today in days_with_activity else today - timedelta(days=1)
    count = 0
    while day in days_with_activity:
        count += 1
        day -= timedelta(days=1)
    return count


# ---------- الحماية: CSRF وتسجيل الدخول ----------
def csrf_token():
    """رمز سري لكل جلسة يُرسل مع كل نموذج، حتى لا ينفذ موقع آخر أوامر باسم المستخدم."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def load_user_and_check_csrf():
    """قبل كل طلب: يحدد اللغة، ويجيب المستخدم المسجّل، ويرفض أي نموذج بدون رمز CSRF صحيح (خطأ 400).

    وعلى Vercel يحوّل الزائر للموقع الرسمي على Cloudflare (موقع واحد وقاعدة بيانات وحدة).
    """
    if os.environ.get("VERCEL") and not os.environ.get("KEEP_VERCEL"):
        return redirect(SITE_URL + request.full_path.rstrip("?"), code=301)
    g.lang = pick_lang(request.cookies.get("lang"), request.accept_languages)
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        g.user = store().get("users", user_id)
        if g.user is None or g.user["disabled"]:
            if g.user is not None:
                flash(_("حسابك موقوف من المشرف. راسلنا من صفحة تواصل معنا."), "error")
            g.user = None
            session.pop("user_id", None)

    if request.method == "POST":
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, _("انتهت صلاحية الصفحة. حدّثها وحاول مرة ثانية."))


def login_required(view):
    """مُزخرِف (decorator): يرجع دالة جديدة تحوّل الزائر لصفحة الدخول إذا ما كان مسجّلًا."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        """يشغّل الصفحة إذا المستخدم مسجّل، وإلا يرجع تحويلًا لصفحة الدخول."""
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        if not g.user["email_verified"]:
            return redirect(url_for("verify_email"))      # لازم يأكد إيميله قبل ما يستخدم الموقع
        if g.user["must_change"] and request.endpoint != "account":
            flash(_("كلمة مرورك مؤقتة من المشرف. غيّرها عشان تكمل."), "error")
            return redirect(url_for("account"))
        return view(*args, **kwargs)
    return wrapper


def log_event(action, detail="", user=None):
    """يسجّل حدثًا في السجل. user الافتراضي هو المستخدم الحالي."""
    user = user if user is not None else g.get("user")
    store().add("logs", {
        "user_id": user["id"] if user else 0,
        "username": user["username"] if user else "",
        "action": action,
        "detail": detail[:200],
        "created_at": now_iso(),
    })


# ---------- الحماية من تخمين كلمات المرور ----------
def client_ip():
    """عنوان جهاز الزائر (IP). Cloudflare و Vercel يحطونه في هيدر خاص."""
    forwarded = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For", "")
    return (forwarded.split(",")[0].strip() or request.remote_addr or "unknown")[:64]


def recent_attempts(key, now=None):
    """عدد المحاولات الغلط للمفتاح key خلال آخر BLOCK_MINUTES دقيقة. ويمسح الأقدم منها."""
    now = now or datetime.now(timezone.utc)
    count = 0
    for attempt in store().all("attempts", key=key):
        moment = to_local(attempt["created_at"])
        if moment and now - moment < timedelta(minutes=BLOCK_MINUTES):
            count += 1
        else:
            store().delete("attempts", id=attempt["id"])      # قديمة: ما نحتاجها
    return count


def blocked(keys):
    """هل أي مفتاح من keys وصل لحد المحاولات؟ (يعني الدخول مقفول الحين)."""
    return any(recent_attempts(key) >= MAX_ATTEMPTS for key in keys)


def record_failure(keys, kind, username):
    """يسجّل محاولة غلط لكل مفتاح. أول ما يوصل مفتاح للحد بالضبط: يسجّل حدث ويرسل تنبيه للإيميل.

    kind = "login" أو "admin". يرجع True إذا هالمحاولة هي اللي قفلت الدخول.
    """
    reached = False
    for key in keys:
        store().add("attempts", {"key": key, "created_at": now_iso()})
        if recent_attempts(key) == MAX_ATTEMPTS:
            reached = True
    if reached and kind == "login":
        owner = next((u for u in store().all("users", email_verified=True)
                      if u["username"].lower() == username.lower()), None)
        if owner:
            with language(owner["lang"]):
                email_user(owner, _("⚠️ محاولات دخول على حسابك"), [
                    _("أهلًا {name}!", name=owner["username"]),
                    "",
                    _("فيه {n} محاولات دخول غلط على حسابك خلال {m} دقائق، فقفلنا الدخول {m} دقائق للحماية.",
                      n=MAX_ATTEMPTS, m=BLOCK_MINUTES),
                    _("عنوان الجهاز (IP): {ip}", ip=client_ip()),
                    "",
                    _("إذا كنت أنت، انتظر شوي وجرب. وإذا ما كنت أنت، غيّر كلمة المرور من صفحة «حسابي»."),
                ])
    if reached:
        action = "admin_blocked" if kind == "admin" else "login_blocked"
        detail = f"{username[:20] or '—'} · {client_ip()}"
        log_event(action, detail)
        where = "لوحة المشرف" if kind == "admin" else "تسجيل الدخول"
        send_alert_email(f"محاولات دخول كثيرة على {where}", [
            f"فيه {MAX_ATTEMPTS} محاولات دخول غلط خلال {BLOCK_MINUTES} دقائق، فقفلنا الدخول {BLOCK_MINUTES} دقائق.",
            "",
            f"المكان: {where}",
            f"اسم المستخدم المكتوب: {username[:40] or '—'}",
            f"عنوان الجهاز (IP): {client_ip()}",
            f"الوقت (UTC): {now_iso()}",
            "",
            "إذا ما كنت أنت، ما يحتاج تسوي شي: الحماية شغالة. وإذا تكررت كثير، غيّر كلمة المرور.",
        ])
    return reached


def clear_failures(keys):
    """يمسح المحاولات الغلط بعد دخول صحيح."""
    for key in keys:
        store().delete("attempts", key=key)


# ---------- الإيميل: رموز التحقق، الاسترجاع، والتنبيهات ----------
def code_hash(user_id, purpose, code):
    """بصمة الرمز (نحفظها بدل الرمز نفسه، فلو أحد شاف القاعدة ما يعرف الرمز)."""
    return hashlib.sha256(f"{user_id}:{purpose}:{code}".encode("utf-8")).hexdigest()


def latest_code(user_id, purpose):
    """آخر رمز مرسل للمستخدم لهالغرض، أو None."""
    codes = store().all("codes", user_id=user_id, purpose=purpose)
    return codes[-1] if codes else None


def code_age(code, now=None):
    """كم ثانية مرت من إرسال الرمز."""
    moment = to_local(code["created_at"])
    now = now or datetime.now(timezone.utc)
    return (now - moment).total_seconds() if moment else 10 ** 9


@contextlib.contextmanager
def language(lang):
    """يكتب الإيميل بلغة المستخدم: داخل هالـ with، الدالة _() تترجم لـ lang."""
    previous = g.get("lang")
    g.lang = lang if lang in LANGS else "ar"
    try:
        yield
    finally:
        g.lang = previous


def email_user(user, subject, lines):
    """يرسل إيميل للمستخدم إذا عنده إيميل. subject و lines لازم تكون مترجمة أصلًا."""
    return send_email(user.get("email"), subject, lines)


def send_verify_code(user, email):
    """يرسل رمز تحقق من 6 أرقام للإيميل email. يرجع "sent" أو "wait" (أرسلنا قبل شوي) أو "failed"."""
    last = latest_code(user["id"], "verify")
    if last and code_age(last) < RESEND_SECONDS:
        return "wait"
    store().delete("codes", user_id=user["id"], purpose="verify")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    store().add("codes", {"user_id": user["id"], "purpose": "verify", "code_hash": code_hash(user["id"], "verify", code),
                          "created_at": now_iso(), "tries": 0})
    with language(user.get("lang")):
        sent = send_email(email, _("رمز التحقق: {code}", code=code), [
            _("أهلًا {name}!", name=user["username"]),
            "",
            _("رمز التحقق من إيميلك في StudyFlow هو:"),
            "",
            f"    {code}",
            "",
            _("الرمز يصلح {n} دقيقة. إذا ما سجلت في StudyFlow، تجاهل هالرسالة.", n=CODE_MINUTES),
        ])
    return "sent" if sent else "failed"


def check_verify_code(user, code):
    """هل الرمز صحيح؟ الرمز يصلح CODE_MINUTES دقيقة و CODE_TRIES محاولات. الصحيح ينمسح بعد استخدامه."""
    last = latest_code(user["id"], "verify")
    code = "".join((code or "").split())
    if last is None or code_age(last) > CODE_MINUTES * 60 or last["tries"] >= CODE_TRIES:
        return False
    if not secrets.compare_digest(last["code_hash"], code_hash(user["id"], "verify", code)):
        store().update("codes", last["id"], tries=last["tries"] + 1)
        return False
    store().delete("codes", user_id=user["id"], purpose="verify")
    return True


def find_reset(token):
    """صاحب رابط الاسترجاع token (والرمز نفسه)، أو (None, None) إذا الرابط غلط أو انتهى."""
    if not token or len(token) > 100:
        return None, None
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    for code in store().all("codes", purpose="reset", code_hash=digest):
        if code_age(code) <= RESET_MINUTES * 60:
            user = store().get("users", code["user_id"])
            if user:
                return user, code
    return None, None


def run_scheduled_jobs(now):
    """يشتغل تلقائيًا كل 5 دقائق على Cloudflare: تذكير قبل المهمة، وملخص الصبح.

    now = الوقت الحالي بتوقيت الرياض. يرجع عدد الإيميلات المرسلة (للاختبار).
    """
    today = now.date().isoformat()
    sent = 0
    for user in store().all("users", email_verified=True):
        if user["disabled"]:
            continue
        tasks = store().all("tasks", user_id=user["id"])
        with language(user["lang"]):
            if user["notify_reminders"]:
                for item in due_soon(tasks, now):
                    task = store().get("tasks", item["id"])
                    if task["reminded"]:
                        continue
                    store().update("tasks", task["id"], reminded=True)
                    notify_user(user, f"⏰ {task['title']}",
                                _("تبدأ الساعة {time} (بعد {n} دقيقة)", time=item["time"], n=item["in"]),
                                f"/focus?task={task['id']}")
                    if email_user(user, _("تذكير: «{title}» الساعة {time}", title=task["title"], time=item["time"]), [
                        _("أهلًا {name}!", name=user["username"]),
                        "",
                        _("مهمتك «{title}» تبدأ الساعة {time} (بعد {n} دقيقة).", title=task["title"], time=item["time"], n=item["in"]),
                        _("التصنيف: {name}", name=task["subject"]),
                        "",
                        _("بالتوفيق! افتح مؤقت التركيز وابدأ: {url}", url=f"{SITE_URL}/focus?task={task['id']}"),
                    ]):
                        sent += 1
            if user["notify_summary"] and now.hour == SUMMARY_HOUR and user["summary_sent"] != today:
                store().update("users", user["id"], summary_sent=today)
                pending = sorted((t for t in tasks if not t["done"]), key=task_sort_key)
                todays = [t for t in pending if t["due_date"] == today]
                late = [t for t in pending if t["due_date"] and t["due_date"] < today]
                if todays or late:
                    lines = [_("صباح الخير {name}! ☀️", name=user["username"]), ""]
                    if todays:
                        lines.append(_("مهامك اليوم ({n}):", n=len(todays)))
                        lines += [f"  • {clock_label(t['due_time']) + ' · ' if t['due_time'] else ''}{t['title']} ({t['subject']})"
                                  for t in todays]
                        lines.append("")
                    if late:
                        lines.append(_("متأخرة ({n}):", n=len(late)))
                        lines += [f"  • {t['title']} ({t['due_date']})" for t in late[:10]]
                        lines.append("")
                    lines.append(_("افتح StudyFlow: {url}", url=SITE_URL))
                    if email_user(user, _("ملخص يومك"), lines):
                        sent += 1
            if (user["notify_weekly"] and now.weekday() == WEEKLY_DAY and now.hour == WEEKLY_HOUR
                    and user["weekly_sent"] != today):
                store().update("users", user["id"], weekly_sent=today)
                report = weekly_report(tasks, store().all("focus", user_id=user["id"]), now.date())
                if email_user(user, _("تقريرك الأسبوعي 📊"), weekly_lines(user, report)):
                    sent += 1
    return sent


# ---------- تنبيهات الجوال (Web Push) ----------
def notify_user(user, title, body, url="/"):
    """ينبه كل أجهزة المستخدم: يحفظ التنبيه، ويرسل push فاضي يصحّي الـ service worker.

    يرجع عدد الأجهزة اللي وصلها. الاشتراك اللي انتهى (404/410) ينمسح.
    """
    subs = store().all("push_subs", user_id=user["id"])
    if not subs or not push.private_key():
        return 0
    store().add("notices", {"user_id": user["id"], "title": title[:120], "body": body[:300], "url": url,
                            "created_at": now_iso()})
    reached = 0
    for sub in subs:
        status = push.send(sub["endpoint"], SITE_URL)
        if status in (404, 410):
            store().delete("push_subs", id=sub["id"])
        elif 200 <= status < 300:
            reached += 1
    return reached


@app.post("/push/subscribe")
@login_required
def push_subscribe():
    """يحفظ اشتراك هالجهاز في التنبيهات (JSON فيه endpoint). أقصى 10 أجهزة لكل مستخدم."""
    endpoint = (request.get_json(silent=True) or {}).get("endpoint", "")
    if not push.allowed_endpoint(endpoint):
        return jsonify(ok=False, error="endpoint"), 400
    store().delete("push_subs", endpoint=endpoint)          # نفس الجهاز ما يتكرر (ولو كان لحساب ثاني)
    mine = store().all("push_subs", user_id=g.user["id"])
    for old in mine[:max(0, len(mine) - 9)]:
        store().delete("push_subs", id=old["id"])
    store().add("push_subs", {"user_id": g.user["id"], "endpoint": endpoint, "created_at": now_iso()})
    return jsonify(ok=True)


@app.post("/push/unsubscribe")
@login_required
def push_unsubscribe():
    """يشيل اشتراك هالجهاز."""
    endpoint = (request.get_json(silent=True) or {}).get("endpoint", "")
    store().delete("push_subs", endpoint=endpoint, user_id=g.user["id"])
    return jsonify(ok=True)


@app.get("/push/pending")
def push_pending():
    """الـ service worker يسأل «وش التنبيهات؟» بعد ما يوصله push. نرجعها ونمسحها (ما تتكرر)."""
    if g.user is None:
        return jsonify(ok=False, notices=[]), 401
    notices = store().all("notices", user_id=g.user["id"])
    store().delete("notices", user_id=g.user["id"])
    return jsonify(ok=True, notices=[{"title": n["title"], "body": n["body"], "url": n["url"]} for n in notices[-5:]])


@app.post("/push/test")
@login_required
def push_test():
    """زر «جرّب تنبيه» في صفحة حسابي. محدود: 5 مرات كل 10 دقائق."""
    keys = [f"push:{g.user['id']}"]
    if blocked(keys):
        return jsonify(ok=False, error="wait"), 429
    store().add("attempts", {"key": keys[0], "created_at": now_iso()})
    reached = notify_user(g.user, _("🔔 التنبيهات شغالة!"), _("بيوصلك تنبيه هنا قبل مهامك بربع ساعة."), "/")
    return jsonify(ok=reached > 0, reached=reached)


# ---------- التقويم (يضيف المهام لتقويم الجوال) ----------
def ics_escape(text):
    """ينظف النص لملف التقويم: الشرطة المائلة والفاصلة والفاصلة المنقوطة والسطر الجديد."""
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def ics_fold(line):
    """يقسم السطر الطويل (أكثر من 75 بايت) زي ما يطلب معيار التقويم: السطر الجاي يبدأ بمسافة."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, current = [], b""
    for ch in line:
        piece = ch.encode("utf-8")
        if len(current) + len(piece) > (75 if not parts else 74):
            parts.append(current.decode("utf-8"))
            current = b""
        current += piece
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def utc_stamp(moment):
    """وقت بصيغة التقويم بتوقيت UTC، مثل 20261216T173000Z."""
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build_calendar(tasks, group_items, now):
    """يبني ملف تقويم (.ics) من المهام: اللي لها وقت = موعد بمدته وتنبيه قبله، واللي بدون وقت = يوم كامل."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//StudyFlow//AR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:StudyFlow", "X-WR-TIMEZONE:Asia/Riyadh",
             "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    stamp = utc_stamp(now)
    events = [(t, f"task-{t['id']}", t["title"], t.get("subject", "")) for t in tasks]
    events += [(t, f"group-{t['id']}", f"👥 {t['title']}", t.get("group_name", "")) for t in group_items]
    for item, uid, title, where in events:
        if not item["due_date"]:
            continue
        day = date.fromisoformat(item["due_date"])
        lines += ["BEGIN:VEVENT", f"UID:{uid}@studyflow", f"DTSTAMP:{stamp}",
                  f"SUMMARY:{ics_escape(('✓ ' if item['done'] else '') + title)}"]
        if where:
            lines.append(f"DESCRIPTION:{ics_escape(where)}")
        if item.get("due_time"):
            start = datetime.combine(day, datetime.strptime(item["due_time"], "%H:%M").time(), RIYADH)
            end = start + timedelta(minutes=item.get("duration") or 60)
            lines += [f"DTSTART:{utc_stamp(start)}", f"DTEND:{utc_stamp(end)}"]
            if not item["done"]:
                lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{ics_escape(title)}",
                          f"TRIGGER:-PT{REMIND_MINUTES}M", "END:VALARM"]
        else:
            lines += [f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
                      f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(line) for line in lines) + "\r\n"


def calendar_for(user):
    """ملف التقويم الكامل لمستخدم: مهامه ومهام مجموعاته اللي لها تاريخ."""
    group_items = []
    for member in store().all("members", user_id=user["id"]):
        group = store().get("groups", member["group_id"])
        if group:
            group_items += [{**t, "group_name": group["name"]} for t in store().all("group_tasks", group_id=group["id"])]
    body = build_calendar(store().all("tasks", user_id=user["id"]), group_items, datetime.now(timezone.utc))
    return Response(body, mimetype="text/calendar", headers={"Cache-Control": "no-cache"})


@app.get("/calendar.ics")
@login_required
def calendar_download():
    """تنزيل ملف التقويم مرة وحدة (يفتحه الجوال ويضيف المهام)."""
    response = calendar_for(g.user)
    response.headers["Content-Disposition"] = "attachment; filename=studyflow.ics"
    return response


@app.get("/calendar/<token>.ics")
def calendar_feed(token):
    """رابط الاشتراك: تطبيق التقويم يسحبه كل شوي فيتحدث لحاله. الرابط السري هو الصلاحية."""
    if len(token) < 20:
        abort(404)
    user = next((u for u in store().all("users", cal_token=token) if not u["disabled"]), None)
    if user is None:
        abort(404)
    return calendar_for(user)


@app.post("/calendar/link")
@login_required
def calendar_link():
    """ينشئ رابط اشتراك جديد (والقديم يوقف) إذا انتشر الرابط."""
    store().update("users", g.user["id"], cal_token=secrets.token_urlsafe(24))
    flash(_("جهّزنا رابط تقويم جديد. الرابط القديم ما يشتغل الحين."), "success")
    return redirect(url_for("schedule") + "#calendar")


def calendar_links(user):
    """روابط الاشتراك للقالب: https و webcal (آيفون) و Google، أو None إذا ما فيه رابط."""
    if not user["cal_token"]:
        return None
    feed = url_for("calendar_feed", token=user["cal_token"], _external=True).replace("http://", "https://", 1)
    webcal = "webcal://" + feed.split("://", 1)[1]
    return {"feed": feed, "webcal": webcal,
            "google": "https://calendar.google.com/calendar/r?cid=" + urllib.parse.quote(webcal, safe="")}


# ---------- الشارات والإنجازات ----------
# كل شارة: رمز، اسم، وصف، والرقم اللي نقيسه (stat) والهدف (goal)
BADGES = [
    {"id": "first", "icon": "✅", "name": "أول خطوة", "desc": "أنجزت أول مهمة", "stat": "done", "goal": 1},
    {"id": "done10", "icon": "🥉", "name": "منجز", "desc": "أنجزت 10 مهام", "stat": "done", "goal": 10},
    {"id": "done50", "icon": "🥈", "name": "منجز محترف", "desc": "أنجزت 50 مهمة", "stat": "done", "goal": 50},
    {"id": "done100", "icon": "🥇", "name": "أسطورة الإنجاز", "desc": "أنجزت 100 مهمة", "stat": "done", "goal": 100},
    {"id": "streak3", "icon": "🔥", "name": "بداية نار", "desc": "3 أيام متتالية فيها إنجاز", "stat": "best_streak", "goal": 3},
    {"id": "streak7", "icon": "🔥", "name": "أسبوع نار", "desc": "7 أيام متتالية فيها إنجاز", "stat": "best_streak", "goal": 7},
    {"id": "streak30", "icon": "🏆", "name": "شهر كامل", "desc": "30 يوم متتالي فيه إنجاز", "stat": "best_streak", "goal": 30},
    {"id": "focus1h", "icon": "⏱️", "name": "ساعة تركيز", "desc": "60 دقيقة في مؤقت التركيز", "stat": "focus_minutes", "goal": 60},
    {"id": "focus10h", "icon": "🧠", "name": "عقل مركّز", "desc": "10 ساعات في مؤقت التركيز", "stat": "focus_minutes", "goal": 600},
    {"id": "planner", "icon": "📅", "name": "المخطط", "desc": "10 مهام لها وقت في الجدول", "stat": "planned", "goal": 10},
    {"id": "early", "icon": "🌅", "name": "صاحي بدري", "desc": "أنجزت مهمة قبل 7 الصبح", "stat": "early", "goal": 1},
    {"id": "night", "icon": "🦉", "name": "بومة الليل", "desc": "أنجزت مهمة بين 12 و 4 الفجر", "stat": "night", "goal": 1},
    {"id": "team", "icon": "🤝", "name": "روح الفريق", "desc": "انضميت لمجموعة دراسة", "stat": "groups", "goal": 1},
]


def badge_stats(user_id, today):
    """الأرقام اللي تحدد الشارات: المنجز، أطول سلسلة، السلسلة الحالية، دقائق التركيز، وغيرها."""
    tasks = store().all("tasks", user_id=user_id)
    focus = store().all("focus", user_id=user_id)
    done_times = [m for t in tasks if t["done"] and (m := to_local(t["done_at"]))]
    active_days = {m.date() for m in done_times} | {m.date() for f in focus if (m := to_local(f["created_at"]))}
    return {"done": len(done_times), "best_streak": longest_streak(active_days),
            "streak": streak(active_days, today), "focus_minutes": sum(f["minutes"] for f in focus),
            "planned": sum(1 for t in tasks if t["due_time"]),
            "early": sum(1 for m in done_times if 4 <= m.hour < 7),
            "night": sum(1 for m in done_times if 0 <= m.hour < 4),
            "groups": len(store().all("members", user_id=user_id))}


def badge_list(stats, seen):
    """كل الشارات مع حالتها: earned (حصلها؟) و pct (نسبة التقدم). اللي انحصلت مرة تبقى."""
    result = []
    for badge in BADGES:
        value = stats[badge["stat"]]
        earned = value >= badge["goal"] or badge["id"] in seen
        result.append({**badge, "value": min(value, badge["goal"]), "earned": earned,
                       "pct": 100 if earned else percent(value, badge["goal"])})
    return result


def new_badges(user):
    """الشارات اللي حصلها المستخدم وما انعرضت له قبل. يحفظها كـ «انعرضت» ويرجعها."""
    seen = set(filter(None, (user["badges_seen"] or "").split(",")))
    earned = [b for b in badge_list(badge_stats(user["id"], local_today()), seen) if b["earned"]]
    fresh = [b for b in earned if b["id"] not in seen]
    if fresh:
        store().update("users", user["id"], badges_seen=",".join(sorted(seen | {b["id"] for b in fresh})))
    return fresh


@app.get("/badges")
@login_required
def badges():
    """صفحة الإنجازات: كل الشارات، المحصّلة والمقفلة مع نسبة التقدم."""
    for badge in new_badges(g.user):
        flash(_("🏅 شارة جديدة: {icon} {name}", icon=badge["icon"], name=_(badge["name"])), "success")
    user = store().get("users", g.user["id"])
    stats = badge_stats(user["id"], local_today())
    items = badge_list(stats, set((user["badges_seen"] or "").split(",")))
    return render_template("badges.html", items=items, stats=stats, earned=sum(b["earned"] for b in items))


def weekly_report(tasks, focus, today):
    """أرقام آخر 7 أيام (اليوم ومعه 6 قبله): المنجز، دقائق التركيز، أفضل يوم، والباقي.

    يرجع قاموس: done, focus_minutes, sessions, best_day (تاريخ أو None), best_count, pending, overdue, prev_done.
    """
    start = today - timedelta(days=6)
    prev_start = start - timedelta(days=7)
    per_day = Counter()
    prev_done = 0
    for t in tasks:
        moment = to_local(t["done_at"]) if t["done"] else None
        if moment and start <= moment.date() <= today:
            per_day[moment.date()] += 1
        elif moment and prev_start <= moment.date() < start:
            prev_done += 1
    week_focus = [f for f in focus if (m := to_local(f["created_at"])) and start <= m.date() <= today]
    best = max(per_day.items(), key=lambda item: (item[1], item[0]), default=(None, 0))
    pending = [t for t in tasks if not t["done"]]
    return {"done": sum(per_day.values()), "focus_minutes": sum(f["minutes"] for f in week_focus),
            "sessions": len(week_focus), "best_day": best[0], "best_count": best[1],
            "pending": len(pending), "prev_done": prev_done,
            "overdue": sum(1 for t in pending if t["due_date"] and t["due_date"] < today.isoformat())}


def weekly_lines(user, report):
    """نص إيميل التقرير الأسبوعي (بلغة المستخدم الحالية)."""
    lines = [_("أهلًا {name}! هذا ملخص أسبوعك في StudyFlow:", name=user["username"]), "",
             _("✅ أنجزت {n} مهام", n=report["done"]),
             _("⏱️ ركّزت {n} دقيقة في {s} جلسات", n=report["focus_minutes"], s=report["sessions"])]
    if report["best_day"]:
        lines.append(_("🏆 أفضل يوم: {day} ({n} مهام)", day=weekday_name(report["best_day"]), n=report["best_count"]))
    diff = report["done"] - report["prev_done"]
    if diff > 0:
        lines.append(_("📈 أحسن من الأسبوع اللي قبله بـ {n} مهام. كمل!", n=diff))
    elif diff < 0:
        lines.append(_("📉 أقل من الأسبوع اللي قبله بـ {n} مهام. هالأسبوع تعوّض!", n=-diff))
    lines += ["", _("باقي عندك {n} مهام، منها {late} متأخرة.", n=report["pending"], late=report["overdue"]),
              "", _("افتح StudyFlow: {url}", url=SITE_URL)]
    return lines


def use_cloudflare_env(env):
    """للمهام المجدولة على Cloudflare (ما فيها طلب): نفتح قاعدة D1 من env."""
    global _store
    if _store is None:
        _store = open_store(env)


def is_ajax():
    """يرجع True إذا الطلب جاء من JavaScript (فيه الهيدر X-Requested-With: fetch)."""
    return request.headers.get("X-Requested-With") == "fetch"


def safe_next(target):
    """نقبل التحويل بعد الدخول لروابط داخل الموقع فقط."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("dashboard")


# ---------- بيانات المستخدم ----------
def my_subjects():
    """تصنيفات المستخدم الحالي مع عدد مهامها والمنجز منها ونسبة الإنجاز."""
    tasks = store().all("tasks", user_id=g.user["id"])
    result = []
    for s in store().all("subjects", user_id=g.user["id"]):
        mine = [t for t in tasks if t["subject"] == s["name"]]
        done = sum(t["done"] for t in mine)
        result.append({**s, "group": s["group"] or DEFAULT_GROUP, "task_count": len(mine),
                       "done_count": done, "percent": percent(done, len(mine))})
    return result


def my_task(task_id):
    """يرجع المهمة رقم task_id إذا كانت للمستخدم الحالي، وإلا يوقف الطلب بخطأ 404."""
    task = store().get("tasks", task_id)
    if task is None or task["user_id"] != g.user["id"]:
        abort(404)
    return task


# ---------- الحسابات ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    """صفحة إنشاء حساب: تتحقق من الاسم وكلمة المرور، وترجع رسالة خطأ واضحة ليعيد المحاولة."""
    if g.user:
        return redirect(url_for("dashboard"))
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        error = (validate_username(username) or validate_email(email)
                 or validate_password(password, request.form.get("confirm", "")))
        users = store().all("users")
        if not error and any(u["username"].lower() == username.lower() for u in users):
            error = _("اسم المستخدم مأخوذ. جرّب اسمًا آخر.")
        if not error and email_taken(email):
            error = _("هذا الإيميل مسجّل بحساب ثاني.")
        if error:
            flash(error, "error")
        else:
            user = store().add("users", {
                "username": username,
                "password_hash": hash_password(password),
                "created_at": now_iso(),
                "email": email.lower(), "email_verified": False, "lang": g.lang,
                "notify_reminders": True, "notify_summary": True, "notify_weekly": True,
            })
            was_admin = session.get("admin_ok")
            session.clear()  # جلسة جديدة بعد الدخول (حماية من سرقة الجلسة)
            if was_admin:
                session["admin_ok"] = True
            session.permanent = True
            session["user_id"] = user["id"]
            log_event("register", user=user)
            send_verify_code(user, user["email"])
            return redirect(url_for("verify_email"))
    return render_template("auth.html", mode="register", username=username,
                           email=request.form.get("email", "") if request.method == "POST" else "")


@app.route("/login", methods=["GET", "POST"])
def login():
    """صفحة تسجيل الدخول: تقارن كلمة المرور بالبصمة المحفوظة، وتسجل المحاولة الفاشلة في السجل."""
    if g.user:
        return redirect(url_for("dashboard"))
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:40]
        password = request.form.get("password", "")
        keys = [f"ip:{client_ip()}", f"user:{username.lower()}"]
        if blocked(keys):
            flash(_("محاولات دخول غلط كثيرة. انتظر {n} دقائق وجرب مرة ثانية.", n=BLOCK_MINUTES), "error")
            return render_template("auth.html", mode="login", username=username), 429
        user = next((u for u in store().all("users") if u["username"].lower() == username.lower()), None)
        if user and user["disabled"] and check_password(user["password_hash"], password):
            flash(_("حسابك موقوف من المشرف. راسلنا من صفحة تواصل معنا."), "error")
            return render_template("auth.html", mode="login", username=username), 403
        if user and check_password(user["password_hash"], password):
            clear_failures(keys)
            was_admin = session.get("admin_ok")
            session.clear()  # جلسة جديدة بعد الدخول (حماية من سرقة الجلسة)
            if was_admin:
                session["admin_ok"] = True
            session.permanent = True
            session["user_id"] = user["id"]
            log_event("login", user=user)
            if not user["email_verified"]:
                if user["email"]:
                    send_verify_code(user, user["email"])
                return redirect(url_for("verify_email"))
            return redirect(safe_next(request.args.get("next")))
        if user:
            log_event("login_failed", user=user)
        if record_failure(keys, "login", username):
            flash(_("محاولات دخول غلط كثيرة. انتظر {n} دقائق وجرب مرة ثانية.", n=BLOCK_MINUTES), "error")
            return render_template("auth.html", mode="login", username=username), 429
        flash(_("اسم المستخدم أو كلمة المرور غير صحيحة."), "error")
    return render_template("auth.html", mode="login", username=username)


@app.route("/verify", methods=["GET", "POST"])
def verify_email():
    """تأكيد الإيميل: نرسل رمز من 6 أرقام ويكتبه المستخدم. والحساب القديم اللي ما له إيميل يضيفه هنا."""
    if g.user is None:
        return redirect(url_for("login"))
    if g.user["email_verified"]:
        return redirect(url_for("dashboard"))
    user = g.user
    if request.method == "POST":
        action = request.form.get("action")
        if action == "email":                                   # يضيف أو يصحح الإيميل
            email = request.form.get("email", "").strip()
            error = validate_email(email) or (_("هذا الإيميل مسجّل بحساب ثاني.") if email_taken(email, user["id"]) else None)
            if error:
                flash(error, "error")
            else:
                user = store().update("users", user["id"], email=email.lower())
                store().delete("codes", user_id=user["id"], purpose="verify")
                send_verify_code(user, user["email"])
                flash(_("أرسلنا رمز لـ {email}.", email=user["email"]), "success")
        elif action == "resend":
            status = send_verify_code(user, user["email"])
            if status == "wait":
                flash(_("انتظر دقيقة قبل ما نرسل رمز ثاني."), "error")
            elif status == "failed":
                flash(_("ما قدرنا نرسل الإيميل الحين. جرب بعد شوي."), "error")
            else:
                flash(_("أرسلنا رمز جديد."), "success")
        else:
            if check_verify_code(user, request.form.get("code", "")):
                store().update("users", user["id"], email_verified=True)
                log_event("verify_email")
                flash(_("تم تأكيد إيميلك! أهلًا {name} 🎉", name=user["username"]), "success")
                return redirect(url_for("subjects") if not store().all("subjects", user_id=user["id"]) else url_for("dashboard"))
            flash(_("الرمز غلط أو انتهى. اطلب رمز جديد إذا احتجت."), "error")
        return redirect(url_for("verify_email"))
    return render_template("verify.html", user=user)


@app.route("/forgot", methods=["GET", "POST"])
def forgot_password():
    """نسيت كلمة المرور: نرسل رابط للإيميل المسجل. الرد نفسه دايمًا (ما نكشف مين عنده حساب)."""
    if request.method == "POST":
        keys = [f"forgot:{client_ip()}"]
        if blocked(keys):
            flash(_("طلبات كثيرة. انتظر {n} دقائق وجرب مرة ثانية.", n=BLOCK_MINUTES), "error")
            return render_template("forgot.html"), 429
        for key in keys:                                        # كل طلب ينحسب، عشان ما أحد يغرق الإيميلات
            store().add("attempts", {"key": key, "created_at": now_iso()})
        wanted = request.form.get("who", "").strip().lower()
        user = next((u for u in store().all("users", email_verified=True)
                     if wanted and not u["disabled"] and wanted in (u["username"].lower(), u["email"].lower())), None)
        if user:
            token = secrets.token_urlsafe(32)
            store().delete("codes", user_id=user["id"], purpose="reset")
            store().add("codes", {"user_id": user["id"], "purpose": "reset", "tries": 0, "created_at": now_iso(),
                                  "code_hash": hashlib.sha256(token.encode("utf-8")).hexdigest()})
            link = url_for("reset_password", token=token, _external=True)
            with language(user["lang"]):
                email_user(user, _("استرجاع كلمة المرور"), [
                    _("أهلًا {name}!", name=user["username"]),
                    "",
                    _("أحد (غالبًا أنت) طلب تغيير كلمة المرور. افتح الرابط هذا خلال {n} دقيقة:", n=RESET_MINUTES),
                    "",
                    link,
                    "",
                    _("إذا ما طلبت هذا، تجاهل الرسالة وكلمة مرورك ما تتغير."),
                ])
            log_event("forgot_password", user=user)
        flash(_("إذا عندك حساب بهالإيميل أو الاسم، وصلك رابط خلال دقيقة. شيك على Spam بعد."), "success")
        return redirect(url_for("login"))
    return render_template("forgot.html")


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    """صفحة كلمة المرور الجديدة من رابط الإيميل. الرابط يشتغل مرة وحدة وخلال RESET_MINUTES دقيقة."""
    user, code = find_reset(token)
    if user is None:
        flash(_("الرابط غلط أو انتهى. اطلب رابط جديد."), "error")
        return redirect(url_for("forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        error = validate_password(password, request.form.get("confirm", ""))
        if error:
            flash(error, "error")
            return render_template("reset.html", token=token), 400
        store().update("users", user["id"], password_hash=hash_password(password))
        store().delete("codes", user_id=user["id"], purpose="reset")
        clear_failures([f"user:{user['username'].lower()}"])
        log_event("reset_password", user=user)
        with language(user["lang"]):
            email_user(user, _("تغيّرت كلمة المرور"), [
                _("أهلًا {name}!", name=user["username"]),
                "",
                _("تغيّرت كلمة مرور حسابك في StudyFlow الحين. إذا ما كنت أنت، راسلنا على طول."),
            ])
        flash(_("تم تغيير كلمة المرور. سجّل دخولك."), "success")
        return redirect(url_for("login"))
    return render_template("reset.html", token=token)


@app.post("/logout")
def logout():
    """يسجل الخروج ويمسح الجلسة، ويرجع لصفحة الدخول."""
    if g.user:
        log_event("logout")
    session.clear()
    flash(_("سجّلت الخروج. نشوفك قريب!"), "success")
    return redirect(url_for("login"))


# ---------- الصفحات الرئيسية ----------
@app.route("/account", methods=["GET", "POST"])
@login_required
def account():
    """صفحة الحساب: معلوماتك، وتغيير كلمة المرور والإيميل والتنبيهات، وحذف الحساب."""
    action = request.form.get("action") if request.method == "POST" else None
    if action == "notify":
        store().update("users", g.user["id"], notify_reminders=bool(request.form.get("notify_reminders")),
                       notify_summary=bool(request.form.get("notify_summary")),
                       notify_weekly=bool(request.form.get("notify_weekly")))
        flash(_("تم حفظ إعدادات التنبيهات."), "success")
        return redirect(url_for("account"))
    if action == "email":
        email = request.form.get("email", "").strip()
        error = None
        if not check_password(g.user["password_hash"], request.form.get("current", "")):
            error = _("كلمة المرور الحالية غير صحيحة.")
        else:
            error = validate_email(email) or (_("هذا الإيميل مسجّل بحساب ثاني.") if email_taken(email, g.user["id"]) else None)
            if not error and email.lower() == g.user["email"]:
                error = _("هذا نفس إيميلك الحالي.")
        if error:
            flash(error, "error")
            return render_template("account.html", **account_stats()), 400
        old = g.user["email"]
        if old:                                                 # ننبه الإيميل القديم احتياطًا
            email_user(g.user, _("تغيّر إيميل حسابك"), [
                _("أهلًا {name}!", name=g.user["username"]),
                "",
                _("إيميل حسابك في StudyFlow تغيّر إلى {email}. إذا ما كنت أنت، راسلنا على طول.", email=email.lower()),
            ])
        user = store().update("users", g.user["id"], email=email.lower(), email_verified=False)
        store().delete("codes", user_id=user["id"], purpose="verify")
        log_event("change_email")
        send_verify_code(user, user["email"])
        return redirect(url_for("verify_email"))
    if action == "password":
        current = request.form.get("current", "")
        new = request.form.get("password", "")
        error = None
        if not check_password(g.user["password_hash"], current):
            error = _("كلمة المرور الحالية غير صحيحة.")
        else:
            error = validate_password(new, request.form.get("confirm", ""))
            if not error and new == current:
                error = _("كلمة المرور الجديدة نفس القديمة.")
        if error:
            flash(error, "error")
            return render_template("account.html", **account_stats()), 400
        store().update("users", g.user["id"], password_hash=hash_password(new), must_change=False)
        log_event("change_password")
        email_user(g.user, _("تغيّرت كلمة المرور"), [
            _("أهلًا {name}!", name=g.user["username"]),
            "",
            _("تغيّرت كلمة مرور حسابك في StudyFlow الحين. إذا ما كنت أنت، راسلنا على طول."),
        ])
        flash(_("تم تغيير كلمة المرور."), "success")
        return redirect(url_for("account"))
    return render_template("account.html", **account_stats())


def account_stats():
    """أرقام صفحة الحساب: تاريخ الإنشاء وعدد التصنيفات والمهام وجلسات التركيز."""
    created = to_local(g.user["created_at"])
    return {"remind_minutes": REMIND_MINUTES,
            "created": f"{created.day} {month_name(created.month)} {created.year}" if created else "",
            "counts": {"subjects": len(store().all("subjects", user_id=g.user["id"])),
                       "tasks": len(store().all("tasks", user_id=g.user["id"])),
                       "focus": len(store().all("focus", user_id=g.user["id"]))}}


def delete_user_data(user_id):
    """يحذف كل بيانات المستخدم: تصنيفاته ومهامه وجلسات تركيزه وسجله ورسائله، ثم الحساب نفسه."""
    for group in store().all("groups", owner_id=user_id):          # مجموعاته تنحذف معه
        delete_group_data(group["id"])
    for table in ("subjects", "tasks", "focus", "logs", "messages", "codes", "members", "push_subs", "notices"):
        store().delete(table, user_id=user_id)
    store().delete("users", id=user_id)


@app.post("/account/delete")
@login_required
def delete_account():
    """يحذف الحساب نهائيًا بعد تأكيد كلمة المرور وكتابة كلمة «حذف»."""
    if not check_password(g.user["password_hash"], request.form.get("password", "")):
        flash(_("كلمة المرور غير صحيحة، ما انحذف الحساب."), "error")
        return redirect(url_for("account"))
    if request.form.get("confirm", "").strip().lower() not in ("حذف", "delete"):
        flash(_("اكتب «حذف» للتأكيد."), "error")
        return redirect(url_for("account"))
    username = g.user["username"]
    delete_user_data(g.user["id"])
    log_event("delete_account", username, user={"id": 0, "username": ""})   # بدون ربط بالحساب المحذوف
    session.clear()
    flash(_("انحذف حسابك وكل بياناته. نتمنى نشوفك مرة ثانية!"), "success")
    return redirect(url_for("dashboard"))


@app.get("/theme/<mode>")
def set_theme(mode):
    """يغيّر شكل الموقع: فاتح أو داكن (أو auto = حسب الجهاز). يتحفظ في كوكي سنة."""
    if mode not in THEMES + ("auto",):
        abort(404)
    response = redirect(safe_next(request.args.get("next")))
    if mode == "auto":
        response.delete_cookie("theme")
    else:
        response.set_cookie("theme", mode, max_age=365 * 24 * 3600, samesite="Lax")
    return response


@app.get("/tasks/export.csv")
@login_required
def export_tasks():
    """ينزّل كل مهام المستخدم كملف CSV (يفتح في Excel بالعربي صح)."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([_("عنوان المهمة"), _("التصنيف"), _("تاريخ التسليم"), _("الوقت"), _("المدة"),
                     _("الأولوية"), _("التكرار"), _("الحالة"), _("تاريخ الإضافة")])
    for t in sorted(store().all("tasks", user_id=g.user["id"]), key=task_sort_key):
        writer.writerow([t["title"], t["subject"], t["due_date"], t["due_time"], t["duration"] or "",
                         t["priority"], t["repeat"], _("مكتملة") if t["done"] else _("غير مكتملة"), t["created_at"][:10]])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=studyflow-tasks.csv"})


def due_soon(tasks, now, minutes=REMIND_MINUTES):
    """المهام غير المنجزة اللي تبدأ اليوم خلال minutes دقيقة من الحين (للتنبيهات)."""
    today, now_min = now.date().isoformat(), now.hour * 60 + now.minute
    soon = []
    for t in tasks:
        if t["done"] or t["due_date"] != today or not t["due_time"]:
            continue
        left = minutes_of(t["due_time"]) - now_min
        if 0 <= left <= minutes:
            soon.append({"id": t["id"], "title": t["title"], "time": clock_label(t["due_time"]), "in": left})
    return sorted(soon, key=lambda s: s["in"])


@app.get("/reminders")
@login_required
def reminders():
    """قائمة المهام اللي موعدها قرب (JSON). main.js يسأل عنها كل دقيقة ويطلع تنبيه."""
    return jsonify(ok=True, tasks=due_soon(store().all("tasks", user_id=g.user["id"]), datetime.now(RIYADH)))


@app.get("/lang/<code>")
def set_language(code):
    """يغيّر لغة الموقع ويرجع لنفس الصفحة. اللغة تُحفظ في كوكي لمدة سنة."""
    if code not in LANGS:
        abort(404)
    response = redirect(safe_next(request.args.get("next")))
    response.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax",
                        secure=bool(os.environ.get("VERCEL")))
    return response


@app.get("/")
def dashboard():
    """الصفحة الرئيسية: صفحة التعريف للزائر، ولوحة التحكم (الأرقام وخطة اليوم) للمسجّل."""
    if g.user is None:
        return render_template("landing.html")  # الزائر يشوف صفحة التعريف ثلاثية الأبعاد
    tasks = store().all("tasks", user_id=g.user["id"])
    subjects = my_subjects()
    total = len(tasks)
    done = sum(t["done"] for t in tasks)
    stats = {"subjects": len(subjects), "total": total, "done": done, "pending": total - done}
    pending = sorted((t for t in tasks if not t["done"]), key=task_sort_key)
    today = local_today().isoformat()
    today_plan = sorted((t for t in tasks if t["due_date"] == today and t["due_time"]), key=task_sort_key)
    focus_today = sum(f["minutes"] for f in my_focus_sessions() if f["local"].date() == local_today())
    suggestion = helper.suggest_next(tasks, datetime.now(RIYADH))
    for badge in new_badges(g.user):
        flash(_("🏅 شارة جديدة: {icon} {name}", icon=badge["icon"], name=_(badge["name"])), "success")
    user = store().get("users", g.user["id"])
    progress = badge_stats(user["id"], local_today())
    earned = sum(b["earned"] for b in badge_list(progress, set((user["badges_seen"] or "").split(","))))
    return render_template("dashboard.html", stats=stats, upcoming_tasks=pending[:5], subjects=subjects,
                           today_plan=today_plan, focus_today=focus_today, suggestion=suggestion,
                           streak_days=progress["streak"], badges_earned=earned, badges_total=len(BADGES))


@app.get("/subjects")
@login_required
def subjects():
    """صفحة التصنيفات مع الفلترة حسب المجموعة والترتيب."""
    all_subjects = my_subjects()
    group_counts = Counter(s["group"] for s in all_subjects)
    current_group = request.args.get("group", "")
    if current_group not in group_counts:
        current_group = ""
    sort = request.args.get("sort", "name")
    if sort not in SORTS:
        sort = "name"

    shown = [s for s in all_subjects if not current_group or s["group"] == current_group]
    shown = sort_subjects(shown, sort)
    return render_template(
        "subjects.html",
        subjects=shown,
        sections=group_subjects(shown),
        groups=sorted(group_counts.items(), key=lambda kv: (kv[0] == DEFAULT_GROUP, kv[0])),
        total=len(all_subjects),
        current_group=current_group,
        sort=sort,
        sorts={key: _(label) for key, label in SORTS.items()},
    )


@app.get("/tasks")
@login_required
def tasks():
    """صفحة المهام: كل مهام المستخدم مع البحث والفلترة."""
    return render_template("tasks.html", tasks=store().all("tasks", user_id=g.user["id"]), subjects=my_subjects())


@app.get("/schedule")
@login_required
def schedule():
    """جدول الأسبوع: كل يوم عمود، والمهام اللي لها وقت توضع حسب ساعتها."""
    today = local_today()
    try:
        start = week_start(date.fromisoformat(request.args.get("week", "")))
    except ValueError:
        start = week_start(today)
    days = [start + timedelta(days=i) for i in range(7)]
    first_hour, last_hour = SCHEDULE_HOURS
    colors = {s["name"]: s["color"] for s in store().all("subjects", user_id=g.user["id"])}

    by_day = {d.isoformat(): {"timed": [], "untimed": []} for d in days}
    for t in store().all("tasks", user_id=g.user["id"]):
        bucket = by_day.get(t["due_date"])
        if bucket is None:
            continue
        item = {**t, "color": colors.get(t["subject"], "#8A94A6")}
        if t["due_time"]:
            start_min = max(minutes_of(t["due_time"]), first_hour * 60)
            length = t["duration"] or 30
            end_min = min(start_min + length, last_hour * 60)
            item.update(top=start_min - first_hour * 60, height=max(end_min - start_min, 20),
                        time=clock_label(t["due_time"]))
            bucket["timed"].append(item)
        else:
            bucket["untimed"].append(item)
    for bucket in by_day.values():
        bucket["timed"].sort(key=task_sort_key)

    hours = [{"label": time_label(datetime(2000, 1, 1, h % 24)), "top": (h - first_hour) * 60}
             for h in range(first_hour, last_hour)]
    week_label = f"{days[0].day} {month_name(days[0].month)} – {days[-1].day} {month_name(days[-1].month)} {days[-1].year}"
    now = datetime.now(RIYADH)
    now_top = (now.hour * 60 + now.minute) - first_hour * 60
    return render_template(
        "schedule.html", days=days, by_day=by_day, hours=hours, today=today, week_label=week_label,
        prev_week=(start - timedelta(days=7)).isoformat(), next_week=(start + timedelta(days=7)).isoformat(),
        is_this_week=start == week_start(today), subjects=my_subjects(), cal=calendar_links(g.user),
        total_minutes=(last_hour - first_hour) * 60, now_top=now_top if 0 <= now_top < (last_hour - first_hour) * 60 else None,
    )


# ---------- المساعد الذكي ----------
def assistant_data():
    """يجمع بيانات المستخدم الحالي اللي يحتاجها المساعد (assistant.py)."""
    tasks = []
    for t in store().all("tasks", user_id=g.user["id"]):
        tasks.append({**t, "done_local": to_local(t["done_at"]) if t["done"] else None})
    return {"tasks": tasks, "focus": my_focus_sessions(), "subjects": store().all("subjects", user_id=g.user["id"]),
            "now": datetime.now(RIYADH)}


def resolve_links(links):
    """يحوّل روابط المساعد [(النوع، النص، معلومة)] إلى [(النص، الرابط)]."""
    result = []
    for link in links:
        kind, label = link[0], link[1]
        if kind == "ask":
            result.append((label, url_for("assistant", q=label)))
        elif kind == "focus":
            task_id = link[2] if len(link) > 2 else None
            result.append((label, url_for("focus", task=task_id) if task_id else url_for("focus")))
        elif kind in LINK_PAGES:
            result.append((label, url_for(LINK_PAGES[kind])))
    return result


# روابط المساعد: النوع -> اسم الصفحة
LINK_PAGES = {"tasks": "tasks", "schedule": "schedule", "subjects": "subjects", "contact": "contact",
              "register": "register", "login": "login", "forgot": "forgot_password", "guide": "guide",
              "groups": "groups", "badges": "badges", "account": "account"}


def assistant_member():
    """هل المساعد يقدر يشوف مهام اللي فاتح الصفحة؟ (مسجّل، ومأكد إيميله، وما عنده كلمة مرور مؤقتة)."""
    return bool(g.get("user") and g.user["email_verified"] and not g.user["must_change"])


def render_reply(question, data):
    """جواب المساعد على سؤال واحد، جاهز للعرض (HTML). data = None للزائر (يجاوب عن الموقع بس)."""
    result = helper.answer(question, data) if data is not None else helper.guest_answer(question)
    result["links"] = resolve_links(result["links"])
    return render_template("_assistant_reply.html", q=question, r=result)


@app.get("/assistant")
def assistant():
    """المساعد صار دائرة عائمة في كل الصفحات، فالرابط القديم يفتح الرئيسية والمساعد مفتوح."""
    return redirect(url_for("dashboard") + "#assistant")


@app.get("/assistant/ask")
def assistant_ask():
    """يرد على سؤال من دائرة المساعد (JavaScript). يرجع JSON فيه الرد كـ HTML.

    أي أحد يقدر يسأل عن الموقع. الأسئلة عن المهام تحتاج حساب (المساعد يقول له يسجل).
    """
    question = request.args.get("q", "").strip()[:200]
    return jsonify(ok=True, html=render_reply(question, assistant_data() if assistant_member() else None))


@app.post("/assistant/plan")
@login_required
def apply_plan():
    """يطبّق خطة المساعد: يحط لكل مهمة في الخطة تاريخ ووقت ومدة، فتطلع في الجدول.

    يتأكد إن كل مهمة للمستخدم الحالي، وما لها وقت (أو وقتها فات لأنها متأخرة)، وإن اليوم هو اليوم أو بكرة،
    والأوقات صحيحة.
    """
    today = local_today()
    day = clean_date(request.form.get("day"))
    if day not in (today.isoformat(), (today + timedelta(days=1)).isoformat()):
        flash(_("الخطة قديمة. حدّث الصفحة وجرب مرة ثانية."), "error")
        return redirect(url_for("assistant"))
    ids = request.form.getlist("task_id")
    starts = request.form.getlist("start")
    ends = request.form.getlist("end")
    applied = 0
    for task_id, start, end in zip(ids, starts, ends):
        task = store().get("tasks", int(task_id)) if task_id.isdigit() else None
        begin, finish = clean_time(start), clean_time(end)
        if task is None or task["user_id"] != g.user["id"] or task["done"] or not begin or not finish:
            continue
        if task["due_time"] and task["due_date"] >= today.isoformat():
            continue                                    # لها وقت جاي: ما نغيّره
        length = minutes_of(finish) - minutes_of(begin)
        if length <= 0:
            continue
        store().update("tasks", task["id"], due_date=day, due_time=begin, duration=clean_duration(length))
        applied += 1
    if applied:
        log_event("assistant_plan", count_label(applied))
        flash(_("تم! حطيت {n} في جدولك.", n=count_label(applied)), "success")
        return redirect(url_for("schedule", week=day))
    flash(_("ما فيه مهام تنضاف للجدول."), "error")
    return redirect(url_for("assistant"))


# ---------- مؤقت التركيز ----------
def my_focus_sessions():
    """جلسات التركيز للمستخدم الحالي مع وقتها المحلي، الأقدم أولًا."""
    sessions = []
    for f in store().all("focus", user_id=g.user["id"]):
        moment = to_local(f["created_at"])
        if moment:
            sessions.append({**f, "local": moment})
    return sessions


@app.get("/focus")
@login_required
def focus():
    """صفحة مؤقت التركيز: المهام غير المنجزة لاختيار وحدة، وإحصائيات الجلسات."""
    today = local_today()
    sessions = my_focus_sessions()
    todays = [f for f in sessions if f["local"].date() == today]
    week_from = today - timedelta(days=6)
    pending = sorted((t for t in store().all("tasks", user_id=g.user["id"]) if not t["done"]), key=task_sort_key)
    chosen = request.args.get("task", type=int)
    stats = {
        "today_minutes": sum(f["minutes"] for f in todays),
        "today_sessions": len(todays),
        "week_minutes": sum(f["minutes"] for f in sessions if f["local"].date() >= week_from),
        "total_sessions": len(sessions),
    }
    recent = [{**f, "time": time_label(f["local"]), "day": day_label(f["local"].date(), today)}
              for f in reversed(sessions[-8:])]
    chart = daily_counts([f["local"] for f in sessions], today, days=7, weights=[f["minutes"] for f in sessions])
    return render_template("focus.html", tasks=pending, chosen=chosen, stats=stats, recent=recent, chart=chart)


@app.post("/focus/log")
@login_required
def log_focus():
    """يحفظ جلسة تركيز انتهت. يرسلها main.js تلقائيًا عند انتهاء المؤقت."""
    minutes = clean_focus_minutes(request.form.get("minutes"))
    if minutes is None:
        if is_ajax():
            return jsonify(ok=False), 400
        flash(_("مدة الجلسة غير صحيحة."), "error")
        return redirect(url_for("focus"))
    task_id = request.form.get("task_id", type=int) or 0
    task = store().get("tasks", task_id) if task_id else None
    if task is None or task["user_id"] != g.user["id"]:
        task, task_id = None, 0
    store().add("focus", {"user_id": g.user["id"], "task_id": task_id, "task_title": task["title"] if task else "",
                          "minutes": minutes, "created_at": now_iso()})
    log_event("focus", f"{minutes} min" + (f" · {task['title']}" if task else ""))
    if is_ajax():
        return jsonify(ok=True, minutes=minutes)
    flash(_("تم حفظ الجلسة: {minutes} دقيقة", minutes=minutes), "success")
    return redirect(url_for("focus"))


@app.get("/history")
@login_required
def history():
    """صفحة السجل: نشاط المستخدم والمهام المنجزة مجمعة حسب اليوم."""
    today = local_today()
    tab = "done" if request.args.get("tab") == "done" else "activity"

    logs = store().all("logs", user_id=g.user["id"])
    activity = []
    for entry in reversed(logs[-300:]):
        moment = to_local(entry["created_at"])
        if moment:
            text = _(MY_ACTIONS.get(entry["action"], entry["action"]))
            activity.append({**entry, "local": moment, "time": time_label(moment), "text": text,
                             "kind": ACTIONS.get(entry["action"], ("", "edit"))[1]})

    tasks = store().all("tasks", user_id=g.user["id"])
    colors = {s["name"]: s["color"] for s in store().all("subjects", user_id=g.user["id"])}
    finished = []
    for t in tasks:
        if t["done"]:
            moment = to_local(t["done_at"]) or to_local(t["created_at"])
            if moment:
                finished.append({**t, "local": moment, "time": time_label(moment),
                                 "color": colors.get(t["subject"], "#8A94A6")})
    finished.sort(key=lambda t: t["local"], reverse=True)

    done_days = {t["local"].date() for t in finished}
    week_from = today - timedelta(days=6)
    summary = {
        "done_total": len(finished),
        "done_week": sum(1 for t in finished if t["local"].date() >= week_from),
        "streak": streak(done_days, today),
        "actions": len(logs),
    }
    chart = daily_counts([t["local"] for t in finished], today)
    return render_template(
        "history.html", tab=tab, summary=summary, chart=chart,
        activity_days=group_by_day(activity, today), done_days=group_by_day(finished, today),
    )


# ---------- إجراءات التصنيفات ----------
@app.post("/subjects/add")
@login_required
def add_subject():
    """يضيف تصنيفًا جديدًا بعد التحقق: الاسم مطلوب وما يتكرر."""
    name = " ".join(request.form.get("name", "").split())[:40]
    existing = store().all("subjects", user_id=g.user["id"])
    if not name:
        flash(_("اكتب اسم التصنيف."), "error")
    elif any(s["name"] == name for s in existing):
        flash(_("هذا التصنيف موجود بالفعل."), "error")
    else:
        group = clean_group(request.form.get("group"))
        store().add("subjects", {"user_id": g.user["id"], "name": name, "group": group,
                                 "color": clean_color(request.form.get("color")), "created_at": now_iso()})
        log_event("add_subject", f"{name} ({group})")
        flash(_("تمت إضافة تصنيف «{name}» في مجموعة «{group}».", name=name, group=group_label(group)), "success")
    return redirect(url_for("subjects"))


@app.post("/subjects/<int:subject_id>/group")
@login_required
def move_subject(subject_id):
    """ينقل التصنيف subject_id لمجموعة ثانية."""
    subject = store().get("subjects", subject_id)
    if subject is None or subject["user_id"] != g.user["id"]:
        abort(404)
    group = clean_group(request.form.get("group"))
    store().update("subjects", subject_id, group=group)
    log_event("move_subject", f"{subject['name']} ← {group}")
    flash(_("نقلت «{name}» إلى مجموعة «{group}».", name=subject["name"], group=group_label(group)), "success")
    return redirect(request.referrer or url_for("subjects"))


@app.post("/subjects/<int:subject_id>/edit")
@login_required
def edit_subject(subject_id):
    """يعدّل اسم التصنيف ولونه ومجموعته. إذا تغيّر الاسم، تنتقل مهامه للاسم الجديد."""
    subject = store().get("subjects", subject_id)
    if subject is None or subject["user_id"] != g.user["id"]:
        abort(404)
    name = " ".join(request.form.get("name", "").split())[:40]
    others = [s for s in store().all("subjects", user_id=g.user["id"]) if s["id"] != subject_id]
    if not name:
        flash(_("اكتب اسم التصنيف."), "error")
    elif any(s["name"] == name for s in others):
        flash(_("هذا التصنيف موجود بالفعل."), "error")
    else:
        group = clean_group(request.form.get("group"))
        store().update("subjects", subject_id, name=name, group=group, color=clean_color(request.form.get("color")))
        if name != subject["name"]:
            for t in store().all("tasks", user_id=g.user["id"], subject=subject["name"]):
                store().update("tasks", t["id"], subject=name)
        log_event("edit_subject", name if name == subject["name"] else f"{subject['name']} ← {name}")
        flash(_("تم حفظ التعديل."), "success")
    return redirect(request.referrer or url_for("subjects"))


@app.post("/subjects/<int:subject_id>/delete")
@login_required
def delete_subject(subject_id):
    """يحذف التصنيف subject_id ومهامه."""
    subject = store().get("subjects", subject_id)
    if subject is None or subject["user_id"] != g.user["id"]:
        abort(404)
    store().delete("subjects", id=subject_id)
    store().delete("tasks", user_id=g.user["id"], subject=subject["name"])  # تُحذف مهامه معه
    log_event("delete_subject", subject["name"])
    flash(_("تم حذف تصنيف «{name}» ومهامه.", name=subject["name"]), "success")
    return redirect(url_for("subjects"))


# ---------- إجراءات المهام ----------
@app.post("/tasks/add")
@login_required
def add_task():
    """يضيف مهمة بعد التحقق من العنوان والتصنيف والتاريخ والوقت والمدة والتكرار."""
    names = {s["name"] for s in store().all("subjects", user_id=g.user["id"])}
    fields, error = task_fields(request.form, names)
    if error:
        flash(error, "error")
        return redirect(safe_next(request.form.get("next") or url_for("tasks")))
    store().add("tasks", {**fields, "user_id": g.user["id"], "done": False, "created_at": now_iso(), "done_at": ""})
    log_event("add_task", fields["title"])
    flash(_("تمت إضافة المهمة."), "success")
    return redirect(safe_next(request.form.get("next") or url_for("tasks")))


@app.post("/tasks/<int:task_id>/toggle")
@login_required
def toggle_task(task_id):
    """يبدّل حالة المهمة task_id (منجزة/غير منجزة). يرجع JSON لطلبات JavaScript."""
    task = my_task(task_id)
    done = not task["done"]
    store().update("tasks", task_id, done=done, done_at=now_iso() if done else "")
    log_event("complete_task" if done else "reopen_task", task["title"])
    repeated = None
    if done and task["repeat"] and task["due_date"]:
        # مهمة متكررة: ننشئ المرة الجاية تلقائيًا، ونشيل التكرار من القديمة عشان ما تتكرر مرتين لو انفتحت
        store().update("tasks", task_id, repeat="")
        repeated = store().add("tasks", {**{k: task[k] for k in ("title", "subject", "due_time", "duration",
                                                                   "priority", "repeat")},
                                         "user_id": g.user["id"], "due_date": next_due(task["due_date"], task["repeat"]),
                                         "done": False, "created_at": now_iso(), "done_at": ""})
    fresh = new_badges(store().get("users", g.user["id"])) if done else []
    if is_ajax():
        return jsonify(ok=True, done=done, repeated=bool(repeated),
                       badges=[f"{b['icon']} {_(b['name'])}" for b in fresh])
    for badge in fresh:
        flash(_("🏅 شارة جديدة: {icon} {name}", icon=badge["icon"], name=_(badge["name"])), "success")
    if repeated:
        flash(_("أضفت المرة الجاية من «{title}» بتاريخ {date}.", title=task["title"], date=repeated["due_date"]), "success")
    return redirect(request.referrer or url_for("tasks"))


@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
@login_required
def edit_task(task_id):
    """صفحة تعديل مهمة: نفس حقول الإضافة. خطأ: ترجع الصفحة برسالة والقيم اللي كتبها."""
    task = my_task(task_id)
    subjects = my_subjects()
    if request.method == "POST":
        fields, error = task_fields(request.form, {s["name"] for s in subjects})
        if error:
            flash(error, "error")
            return render_template("task_edit.html", task={**task, **request.form.to_dict()}, subjects=subjects), 400
        store().update("tasks", task_id, reminded=False, **fields)   # الوقت يمكن تغيّر، فنذكّره من جديد
        log_event("edit_task", fields["title"])
        flash(_("تم حفظ التعديل."), "success")
        return redirect(safe_next(request.form.get("next") or url_for("tasks")))
    return render_template("task_edit.html", task=task, subjects=subjects)


@app.post("/tasks/<int:task_id>/delete")
@login_required
def delete_task(task_id):
    """يحذف المهمة task_id إذا كانت للمستخدم الحالي."""
    task = my_task(task_id)
    store().delete("tasks", id=task_id)
    log_event("delete_task", task["title"])
    flash(_("تم حذف المهمة."), "success")
    return redirect(request.referrer or url_for("tasks"))


# ---------- مجموعات الدراسة ----------
def new_group_code():
    """رمز دعوة جديد من 6 حروف/أرقام ما استخدمته مجموعة ثانية."""
    taken = {grp["code"] for grp in store().all("groups")}
    while True:
        code = "".join(secrets.choice(CODE_CHARS) for _i in range(6))
        if code not in taken:
            return code


def clean_group_name(value):
    """اسم المجموعة بعد التنظيف (بدون مسافات زايدة، أقصى 40 حرف)، أو "" إذا فاضي."""
    return " ".join((value or "").split())[:40]


def my_group(group_id):
    """المجموعة group_id إذا المستخدم الحالي عضو فيها، وإلا 404."""
    group = store().get("groups", group_id)
    if group is None or not store().all("members", group_id=group_id, user_id=g.user["id"]):
        abort(404)
    return group


def delete_group_data(group_id):
    """يحذف المجموعة وأعضاءها ومهامها."""
    for table in ("members", "group_tasks"):
        store().delete(table, group_id=group_id)
    store().delete("groups", id=group_id)


def group_board(group, today):
    """ترتيب أعضاء المجموعة حسب المهام المنجزة في آخر 7 أيام (ثم دقائق التركيز).

    نعرض أرقام بس، ما نعرض عناوين مهامهم الخاصة.
    """
    start = today - timedelta(days=6)
    board = []
    for member in store().all("members", group_id=group["id"]):
        user = store().get("users", member["user_id"])
        if user is None:
            continue
        done = sum(1 for t in store().all("tasks", user_id=user["id"], done=True)
                   if (m := to_local(t["done_at"])) and start <= m.date() <= today)
        minutes = sum(f["minutes"] for f in store().all("focus", user_id=user["id"])
                      if (m := to_local(f["created_at"])) and start <= m.date() <= today)
        board.append({"name": user["username"], "done": done, "minutes": minutes,
                      "me": user["id"] == g.user["id"], "owner": user["id"] == group["owner_id"]})
    board.sort(key=lambda row: (-row["done"], -row["minutes"], row["name"].lower()))
    return board


@app.get("/groups")
@login_required
def groups():
    """صفحة مجموعات الدراسة: مجموعاتي، وإنشاء مجموعة، والانضمام برمز."""
    mine = []
    for member in store().all("members", user_id=g.user["id"]):
        group = store().get("groups", member["group_id"])
        if group:
            group_tasks = store().all("group_tasks", group_id=group["id"])
            mine.append({**group, "members": len(store().all("members", group_id=group["id"])),
                         "open": sum(1 for t in group_tasks if not t["done"])})
    return render_template("groups.html", groups=mine)


@app.post("/groups/new")
@login_required
def create_group():
    """ينشئ مجموعة جديدة، وصاحبها يصير أول عضو."""
    name = clean_group_name(request.form.get("name"))
    if not name:
        flash(_("اكتب اسم المجموعة."), "error")
        return redirect(url_for("groups"))
    if len(store().all("groups", owner_id=g.user["id"])) >= 10:
        flash(_("وصلت للحد: 10 مجموعات لكل شخص."), "error")
        return redirect(url_for("groups"))
    group = store().add("groups", {"name": name, "code": new_group_code(), "owner_id": g.user["id"], "created_at": now_iso()})
    store().add("members", {"group_id": group["id"], "user_id": g.user["id"], "created_at": now_iso()})
    log_event("create_group", name)
    flash(_("انشأت المجموعة! شارك رمز الدعوة {code} مع أخوياك.", code=group["code"]), "success")
    return redirect(url_for("group_page", group_id=group["id"]))


@app.post("/groups/join")
@login_required
def join_group():
    """ينضم لمجموعة برمز الدعوة. الرموز الغلط الكثيرة تنقفل (عشان ما أحد يخمّن الرموز)."""
    keys = [f"join:{g.user['id']}"]
    if blocked(keys):
        flash(_("طلبات كثيرة. انتظر {n} دقائق وجرب مرة ثانية.", n=BLOCK_MINUTES), "error")
        return redirect(url_for("groups"))
    code = "".join(request.form.get("code", "").split()).upper()[:12]
    group = next(iter(store().all("groups", code=code)), None) if code else None
    if group is None:
        store().add("attempts", {"key": keys[0], "created_at": now_iso()})
        flash(_("الرمز غلط. تأكد منه وجرب مرة ثانية."), "error")
        return redirect(url_for("groups"))
    if store().all("members", group_id=group["id"], user_id=g.user["id"]):
        return redirect(url_for("group_page", group_id=group["id"]))
    if len(store().all("members", group_id=group["id"])) >= GROUP_MAX_MEMBERS:
        flash(_("المجموعة مليانة ({n} عضو).", n=GROUP_MAX_MEMBERS), "error")
        return redirect(url_for("groups"))
    store().add("members", {"group_id": group["id"], "user_id": g.user["id"], "created_at": now_iso()})
    log_event("join_group", group["name"])
    flash(_("انضميت لمجموعة «{name}» 🎉", name=group["name"]), "success")
    return redirect(url_for("group_page", group_id=group["id"]))


@app.get("/groups/<int:group_id>")
@login_required
def group_page(group_id):
    """صفحة مجموعة: الترتيب الأسبوعي، والمهام المشتركة، ورمز الدعوة."""
    group = my_group(group_id)
    today = local_today()
    items = sorted(store().all("group_tasks", group_id=group_id),
                   key=lambda t: (t["done"], t["due_date"] or "9999", t["id"]))
    for t in items:
        if t["due_date"]:
            t["due_label"] = day_label(date.fromisoformat(t["due_date"]), today)
    return render_template("group.html", group=group, board=group_board(group, today), items=items,
                           is_owner=group["owner_id"] == g.user["id"], today=today.isoformat())


@app.post("/groups/<int:group_id>/tasks")
@login_required
def add_group_task(group_id):
    """يضيف مهمة مشتركة للمجموعة (أي عضو يقدر)."""
    group = my_group(group_id)
    title = " ".join(request.form.get("title", "").split())[:120]
    if not title:
        flash(_("اكتب عنوان المهمة"), "error")
    elif len(store().all("group_tasks", group_id=group_id)) >= 200:
        flash(_("وصلت المجموعة للحد: 200 مهمة. احذف المنجزة."), "error")
    else:
        store().add("group_tasks", {"group_id": group_id, "title": title, "due_date": clean_date(request.form.get("due_date")),
                                    "done": False, "done_by": "", "created_by": g.user["id"], "created_at": now_iso()})
        log_event("group_task", f"{group['name']} · {title}")
    return redirect(url_for("group_page", group_id=group_id))


@app.post("/groups/<int:group_id>/tasks/<int:task_id>/toggle")
@login_required
def toggle_group_task(group_id, task_id):
    """يعلّم المهمة المشتركة منجزة (ويحفظ مين أنجزها) أو يرجعها."""
    my_group(group_id)
    task = store().get("group_tasks", task_id)
    if task is None or task["group_id"] != group_id:
        abort(404)
    done = not task["done"]
    store().update("group_tasks", task_id, done=done, done_by=g.user["username"] if done else "")
    return redirect(url_for("group_page", group_id=group_id))


@app.post("/groups/<int:group_id>/tasks/<int:task_id>/delete")
@login_required
def delete_group_task(group_id, task_id):
    """يحذف مهمة مشتركة: اللي أضافها أو صاحب المجموعة بس."""
    group = my_group(group_id)
    task = store().get("group_tasks", task_id)
    if task is None or task["group_id"] != group_id:
        abort(404)
    if g.user["id"] not in (task["created_by"], group["owner_id"]):
        abort(403)
    store().delete("group_tasks", id=task_id)
    return redirect(url_for("group_page", group_id=group_id))


@app.post("/groups/<int:group_id>/leave")
@login_required
def leave_group(group_id):
    """يطلع من المجموعة. إذا صاحبها طلع: تنحذف المجموعة كلها."""
    group = my_group(group_id)
    if group["owner_id"] == g.user["id"]:
        delete_group_data(group_id)
        log_event("delete_group", group["name"])
        flash(_("انحذفت المجموعة «{name}».", name=group["name"]), "success")
    else:
        store().delete("members", group_id=group_id, user_id=g.user["id"])
        log_event("leave_group", group["name"])
        flash(_("طلعت من مجموعة «{name}».", name=group["name"]), "success")
    return redirect(url_for("groups"))


@app.post("/groups/<int:group_id>/code")
@login_required
def new_code(group_id):
    """صاحب المجموعة يغيّر رمز الدعوة (إذا انتشر الرمز القديم)."""
    group = my_group(group_id)
    if group["owner_id"] != g.user["id"]:
        abort(403)
    store().update("groups", group_id, code=new_group_code())
    flash(_("تغيّر رمز الدعوة. الرمز القديم ما يشتغل الحين."), "success")
    return redirect(url_for("group_page", group_id=group_id))


# ---------- تطبيق على الجوال (PWA) ----------
@app.get("/manifest.webmanifest")
def manifest():
    """بيانات التطبيق: الاسم والأيقونة والألوان، عشان الجوال يقدر «يثبّت» الموقع كتطبيق."""
    small, big = url_for("static", filename="img/icon-192.png"), url_for("static", filename="img/icon-512.png")
    data = {
        "name": "StudyFlow", "short_name": "StudyFlow", "lang": g.lang, "dir": "rtl" if g.lang == "ar" else "ltr",
        "description": _("نظّم يومك، وتابع إنجازك."),
        "start_url": "/?source=app", "scope": "/", "display": "standalone",
        "background_color": "#F6F7FB", "theme_color": "#0FA97A",
        "icons": [{"src": small, "sizes": "192x192", "type": "image/png", "purpose": "any"},
                  {"src": big, "sizes": "512x512", "type": "image/png", "purpose": "any"},
                  {"src": big, "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
        "shortcuts": [{"name": _("المهام"), "url": "/tasks"}, {"name": _("مؤقت التركيز"), "url": "/focus"},
                      {"name": _("الجدول"), "url": "/schedule"}],
    }
    return Response(json.dumps(data, ensure_ascii=False), mimetype="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    """ملف service worker لازم يكون في أول الموقع (/) عشان يشتغل على كل الصفحات."""
    response = app.view_functions["static"](filename="js/sw.js")
    response.headers["Content-Type"] = "text/javascript; charset=utf-8"
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.get("/offline")
def offline():
    """الصفحة اللي تطلع إذا النت مقطوع (يحفظها الـ service worker)."""
    return render_template("offline.html")


# ---------- صفحات التذييل ----------
@app.get("/guide")
def guide():
    """صفحة دليل الاستخدام."""
    return render_template("guide.html")


TEAM = [
    {"slug": "rawaf", "name": "رواف عسيري", "name_en": "Rawaf Asiri", "role": "Project Leader & Python Developer",
     "items": ["قيادة الفريق وتوزيع المهام", "برمجة الوظائف الأساسية بـ Python", "الإشراف على جودة المشروع", "تجهيز العرض النهائي"]},
    {"slug": "mohammed", "name": "محمد الشهراني", "name_en": "Mohammed Alshahrani", "role": "Frontend Developer",
     "items": ["تصميم واجهة الموقع", "بناء لوحة التحكم وصفحات التصنيفات والمهام", "HTML وCSS وJavaScript", "تحسين تجربة المستخدم"]},
    {"slug": "ayed", "name": "عائض القحطاني", "name_en": "Ayed Alqahtani", "role": "Backend & Data Developer",
     "items": ["تطوير Flask", "إدارة ملفات CSV وقاعدة البيانات", "حفظ واسترجاع البيانات", "ربط الواجهة بالوظائف والاختبارات"]},
    {"slug": "fahad", "name": "فهد القحطاني", "name_en": "Fahad Alqahtani", "role": "QA Tester",
     "items": ["تجربة الموقع على الجوال والكمبيوتر", "البحث عن الأخطاء وتسجيلها", "تشغيل الاختبارات ومراجعتها", "تجربة سيناريوهات المستخدم"]},
]


def team_photo(slug):
    """مسار صورة العضو داخل static إذا وُجدت (jpg أو png أو webp)، وإلا None.

    على Cloudflare ما فيه ملفات، فنشيك على قائمة الملفات المحفوظة داخل الكود (STATIC_FILES).
    """
    embedded = app.config.get("STATIC_FILES")
    for ext in ("jpg", "jpeg", "png", "webp"):
        path = f"img/team/{slug}.{ext}"
        if path in embedded if embedded is not None else os.path.exists(os.path.join(app.static_folder, path)):
            return path
    return None


@app.get("/developers")
def developers():
    """صفحة المطورين: أعضاء الفريق بلغة الصفحة."""
    english = current_lang() == "en"
    team = [{**member, "name": member["name_en"] if english else member["name"],
             "items": [_(item) for item in member["items"]], "photo": team_photo(member["slug"])} for member in TEAM]
    return render_template("developers.html", team=team)


@app.route("/contact", methods=["GET", "POST"])
def contact():
    """صفحة تواصل معنا: تحفظ الرسالة وترسلها لإيميل الموقع إذا كان مضبوطًا."""
    if request.method == "POST":
        if request.form.get("website"):  # حقل مخفي: لو تعبّأ فهو برنامج آلي وليس إنسانًا
            return redirect(url_for("contact"))
        body = request.form.get("body", "").strip()
        name = " ".join(request.form.get("name", "").split())[:60]
        raw_email = request.form.get("email", "").strip()
        email = clean_email(raw_email)
        if len(body) < 5:
            flash(_("اكتب رسالتك (5 أحرف على الأقل)."), "error")
            return render_template("contact.html", name=name, body=body, email=raw_email)
        if raw_email and not email:
            flash(_("البريد الإلكتروني غير صحيح. صحّحه أو اتركه فارغًا."), "error")
            return render_template("contact.html", name=name, body=body, email=raw_email)
        message = store().add("messages", {
            "user_id": g.user["id"] if g.user else 0,
            "username": g.user["username"] if g.user else "",
            "name": name, "email": email, "body": body[:1000], "created_at": now_iso(),
        })
        log_event("contact", body[:60])
        emailed = send_contact_email(message)  # يرسلها لإيميل الموقع إذا كان مضبوطًا
        store().update("messages", message["id"], emailed=emailed, email_error=message.get("email_error", ""))
        flash(_("وصلتنا رسالتك، شكرًا لك!"), "success")
        return redirect(url_for("contact"))
    return render_template("contact.html", name="", body="", email="")


# ---------- الصفحة السرية: السجلات والإحصائيات ----------
# بصمة (SHA-256) رابط المشرف. البصمة نفسها ما تكشف الرابط، فوجودها في الكود آمن.
# يمكن تغيير الرابط بوضع ADMIN_TOKEN جديد في إعدادات Vercel، فيُتجاهل هذا السطر.
ADMIN_TOKEN_SHA256 = "d20ff855d3d5b466ac79f4a910e48ee1bf8f28b8836722f56280255da45924e6"


def admin_token_ok(token):
    """هل الرمز في الرابط هو رمز المشرف الصحيح؟"""
    if not token:
        return False
    expected = os.environ.get("ADMIN_TOKEN", "")
    if expected:
        return len(expected) >= 16 and secrets.compare_digest(token, expected)
    digest = hashlib.sha256(token.encode()).hexdigest()
    return secrets.compare_digest(digest, ADMIN_TOKEN_SHA256)


# حساب المشرف: اسم وكلمة مرور خاصة، مطلوبة مع الرابط السري.
# نحفظ بصمة كلمة المرور فقط (PBKDF2، انظر passwords.py)، فوجودها في الكود ما يكشف كلمة المرور.
# يمكن تغييرهما بوضع ADMIN_USERNAME و ADMIN_PASSWORD في إعدادات Vercel.
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD_HASH = (
    "pbkdf2:sha256:30000$2a55f14871aa43b5167333607a561e6b$0e42d"
    "e5a883412bf1524d3ef7b0cbbcbc3d56e62eb69323317c1c544ad92f3a6"
)


def admin_login_ok(username, password):
    """هل اسم المشرف وكلمة مروره صحيحة؟"""
    expected_user = os.environ.get("ADMIN_USERNAME", ADMIN_USERNAME)
    if not username or not password:
        return False
    if not secrets.compare_digest(username.strip().lower(), expected_user.lower()):
        return False
    env_password = os.environ.get("ADMIN_PASSWORD", "")
    if env_password:
        return len(env_password) >= 8 and secrets.compare_digest(password, env_password)
    return check_password(ADMIN_PASSWORD_HASH, password)


def is_admin():
    """هل اللي فاتح الصفحة مشرف؟ (دخل من الرابط السري، أو حسابه نفسه حساب مشرف)."""
    return bool(session.get("admin_ok") or (g.get("user") and g.user["is_admin"]))


def admin_gate(token=None):
    """يقرر من يدخل صفحة المشرف.

    - الرابط غلط، أو بدون رابط ولا دخول مشرف: الصفحة «غير موجودة» حتى لا يُعرف أنها موجودة.
    - الرابط صحيح لكن ما سجّل دخول المشرف: نعرض نموذج دخول المشرف.
    - سجّل دخول المشرف: يرجع None وتفتح الصفحة.
    """
    if is_admin():
        return None
    if token is not None and not admin_token_ok(token):
        abort(404)
    if token is None:
        abort(404)
    return render_template("admin_login.html", token=token, username="")


@app.post("/admin/<token>")
def admin_login(token):
    """يتحقق من اسم المشرف وكلمة مروره بعد الرابط السري. خطأ: يرجع النموذج برسالة (401)."""
    if not admin_token_ok(token):
        abort(404)
    username = request.form.get("username", "")[:40]
    keys = [f"admin:{client_ip()}"]
    if blocked(keys):
        flash(_("محاولات دخول غلط كثيرة. انتظر {n} دقائق وجرب مرة ثانية.", n=BLOCK_MINUTES), "error")
        return render_template("admin_login.html", token=token, username=username.strip()[:20]), 429
    if admin_login_ok(username, request.form.get("password", "")):
        clear_failures(keys)
        session["admin_ok"] = True
        session.permanent = True
        log_event("admin_login", username.strip()[:20])
        return redirect(url_for("admin"))
    log_event("admin_login_failed", username.strip()[:20])
    record_failure(keys, "admin", username.strip())
    flash(_("اسم المشرف أو كلمة المرور غير صحيحة."), "error")
    return render_template("admin_login.html", token=token, username=username.strip()[:20]), 401


@app.get("/admin")
@app.get("/admin/<token>")
def admin(token=None):
    """لوحة المشرف: الإحصائيات والسجلات والرسائل. بدون صلاحية ترجع 404."""
    gate = admin_gate(token)
    if gate is not None:
        return gate
    today = local_today()
    users = store().all("users")
    logs = store().all("logs")
    tasks = store().all("tasks")
    messages = store().all("messages")

    for entry in logs:
        entry["local"] = to_local(entry["created_at"])
    logs = [e for e in logs if e["local"]]
    week_from = today - timedelta(days=6)
    done_tasks = sum(t["done"] for t in tasks)
    user_moments = [to_local(u["created_at"]) for u in users]

    kpis = [
        (_("المستخدمون"), len(users), _("+{n} هذا الأسبوع", n=sum(1 for m in user_moments if m and m.date() >= week_from))),
        (_("المهام"), len(tasks), _("{n} منجزة", n=done_tasks)),
        (_("نسبة الإنجاز"), f"{percent(done_tasks, len(tasks))}%", _("من كل المهام")),
        (_("أحداث اليوم"), sum(1 for e in logs if e["local"].date() == today), _("{n} حدث إجمالًا", n=len(logs))),
        (_("نشطون هذا الأسبوع"), len({e["user_id"] for e in logs if e["user_id"] and e["local"].date() >= week_from}), _("مستخدم سجّل نشاطًا")),
        (_("الرسائل"), len(messages), _("من صفحة تواصل معنا")),
    ]

    by_action = Counter(e["action"] for e in logs)
    top_action = max(by_action.values(), default=0)
    actions = [{"name": _(ACTIONS.get(a, (a,))[0]), "count": c, "width": percent(c, top_action)}
               for a, c in by_action.most_common()]

    per_user = Counter(e["username"] for e in logs if e["username"])
    task_counts = Counter(t["user_id"] for t in tasks)
    done_counts = Counter(t["user_id"] for t in tasks if t["done"])
    last_seen = {}
    for e in logs:
        if e["username"]:
            last_seen[e["username"]] = e["local"]
    id_by_name = {u["username"]: u["id"] for u in users}
    top_users = []
    for name, count in per_user.most_common(8):
        uid = id_by_name.get(name, 0)
        seen = last_seen.get(name)
        top_users.append({"name": name, "events": count, "tasks": task_counts.get(uid, 0),
                          "done": done_counts.get(uid, 0),
                          "seen": f"{day_label(seen.date(), today)} {time_label(seen)}" if seen else ""})

    # فلترة جدول السجل
    f_user = request.args.get("user", "")
    f_action = request.args.get("action", "")
    filtered = [e for e in logs if (not f_user or e["username"] == f_user) and (not f_action or e["action"] == f_action)]
    show_all = request.args.get("all") == "1"
    limit = 500 if show_all else 40
    rows = []
    for e in reversed(filtered[-limit:]):
        rows.append({**e, "when": f"{day_label(e['local'].date(), today)} {time_label(e['local'])}",
                     "label": _(ACTIONS.get(e["action"], (e["action"], "edit"))[0]),
                     "kind": ACTIONS.get(e["action"], ("", "edit"))[1]})

    inbox = []
    for m in reversed(messages[-50:]):
        moment = to_local(m["created_at"])
        inbox.append({**m, "when": f"{day_label(moment.date(), today)} {time_label(moment)}" if moment else "",
                      "error_text": MAIL_REASONS.get(m["email_error"], "")})
    mail = mail_settings()
    mail_status = {"ok": mail is not None, "to": mail[2] if mail else ""}

    chart = daily_counts([e["local"] for e in logs], today)
    summary_text = (
        _("إحصائيات StudyFlow — {date}", date=today.isoformat()) + "\n"
        + _("المستخدمون: {n}", n=len(users)) + "\n"
        + _("المهام: {total} (منجزة {done}، نسبة {pct}%)", total=len(tasks), done=done_tasks,
            pct=percent(done_tasks, len(tasks))) + "\n"
        + _("الأحداث في آخر 14 يومًا: {n}", n=sum(c["count"] for c in chart)) + "\n"
        + _("رسائل التواصل: {n}", n=len(messages))
    )
    all_users = []
    for u in reversed(users):
        created = to_local(u["created_at"])
        all_users.append({**u, "tasks": task_counts.get(u["id"], 0),
                          "joined": f"{day_label(created.date(), today)}" if created else ""})
    return render_template(
        "admin.html", kpis=kpis, chart=chart, actions=actions, top_users=top_users, all_users=all_users,
        rows=rows, total_rows=len(filtered), show_all=show_all, inbox=inbox, summary_text=summary_text,
        usernames=sorted(per_user), action_names={k: _(v[0]) for k, v in ACTIONS.items()},
        f_user=f_user, f_action=f_action, mail_status=mail_status,
    )


@app.get("/admin/logs.csv")
@app.get("/admin/<token>/logs.csv")
def admin_logs_csv(token=None):
    """تنزيل كل السجلات كملف CSV."""
    gate = admin_gate(token)
    if gate is not None:
        return gate
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["id", _("الوقت (الرياض)"), _("المستخدم"), _("الحدث"), _("التفاصيل")])
    for e in store().all("logs"):
        moment = to_local(e["created_at"])
        writer.writerow([e["id"], moment.strftime("%Y-%m-%d %H:%M") if moment else "", e["username"],
                         _(ACTIONS.get(e["action"], (e["action"],))[0]), e["detail"]])
    data = "﻿" + out.getvalue()  # BOM حتى يفتحه Excel بالعربي صحيح
    return Response(data, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=studyflow-logs.csv"})


def temp_password():
    """كلمة مرور مؤقتة سهلة القراءة مثل «K7MP-3QXA» (بدون حروف تتلخبط مثل O و 0)."""
    raw = "".join(secrets.choice(CODE_CHARS) for _i in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def admin_create_user(username, email="", make_admin=False):
    """ينشئ حساب من لوحة المشرف بكلمة مرور مؤقتة. يرجع (الحساب، كلمة المرور) أو (None، رسالة الخطأ).

    الإيميل اختياري: لو انكتب يعتبر مؤكّد، ولو ما انكتب المستخدم يضيفه أول ما يدخل.
    """
    username, email = username.strip(), email.strip().lower()
    error = validate_username(username)
    if not error and any(u["username"].lower() == username.lower() for u in store().all("users")):
        error = _("اسم المستخدم مأخوذ. جرّب اسمًا آخر.")
    if not error and email:
        error = validate_email(email) or (_("هذا الإيميل مسجّل بحساب ثاني.") if email_taken(email) else None)
    if error:
        return None, error
    password = temp_password()
    user = store().add("users", {
        "username": username, "password_hash": hash_password(password), "created_at": now_iso(),
        "email": email, "email_verified": bool(email), "lang": g.lang, "is_admin": make_admin, "must_change": True,
        "notify_reminders": True, "notify_summary": True, "notify_weekly": True,
    })
    log_event("admin_create_user", username, user=admin_actor())
    return user, password


def admin_actor():
    """مين المشرف اللي سوّى الإجراء (للسجل): حسابه لو داخل بحساب، أو «المشرف» لو دخل من الرابط السري."""
    return g.user if g.get("user") else {"id": 0, "username": ""}


@app.route("/admin/users", methods=["GET", "POST"])
def admin_users():
    """إدارة المستخدمين: إنشاء حساب أو عدة حسابات، والبحث، وكل الإجراءات على كل حساب."""
    if not is_admin():
        abort(404)
    created, errors = [], []
    if request.method == "POST":
        if request.form.get("action") == "bulk":
            lines = [line.strip() for line in request.form.get("lines", "").splitlines() if line.strip()]
            if len(lines) > 50:
                errors.append(_("أقصى شي 50 حساب في المرة."))
                lines = []
            for line in lines:
                name, _sep, email = line.replace("،", ",").partition(",")
                user, result = admin_create_user(name, email)
                if user:
                    created.append({"username": user["username"], "password": result, "email": user["email"]})
                else:
                    errors.append(f"{name.strip() or '—'}: {result}")
        else:
            user, result = admin_create_user(request.form.get("username", ""), request.form.get("email", ""),
                                             bool(request.form.get("is_admin")))
            if user:
                created.append({"username": user["username"], "password": result, "email": user["email"]})
            else:
                errors.append(result)
    query = request.args.get("q", "").strip().lower()
    today = local_today()
    task_counts = Counter(t["user_id"] for t in store().all("tasks"))
    rows = []
    for u in reversed(store().all("users")):
        if query and query not in u["username"].lower() and query not in u["email"].lower():
            continue
        joined = to_local(u["created_at"])
        rows.append({**u, "tasks": task_counts.get(u["id"], 0), "joined": day_label(joined.date(), today) if joined else "",
                     "me": bool(g.get("user")) and g.user["id"] == u["id"]})
    response = render_template("admin_users.html", rows=rows, created=created, errors=errors, query=query,
                               total=len(store().all("users")))
    return response, (400 if errors and not created else 200)


@app.post("/admin/users/<int:user_id>/<action>")
def admin_user_action(user_id, action):
    """إجراء المشرف على حساب: إيقاف، إرجاع، حذف، كلمة مرور مؤقتة، تأكيد الإيميل، إعطاء أو سحب صلاحية المشرف."""
    if not is_admin():
        abort(404)
    user = store().get("users", user_id)
    actions = ("disable", "enable", "delete", "reset", "verify", "make_admin", "remove_admin")
    if user is None or action not in actions:
        abort(404)
    back = redirect(request.form.get("next") if (request.form.get("next") or "").startswith("/admin") else url_for("admin_users"))
    me = g.get("user") and g.user["id"] == user_id
    if me and action in ("disable", "delete", "remove_admin"):
        flash(_("ما تقدر تسوي هذا على حسابك أنت."), "error")
        return back
    if user["is_admin"] and action in ("disable", "delete"):      # لازم تسحب الصلاحية أول
        flash(_("هذا حساب مشرف. اسحب منه صلاحية المشرف أول."), "error")
        return back
    name = user["username"]
    if action == "delete":
        if request.form.get("confirm", "").strip() != name:
            flash(_("اكتب اسم المستخدم بالضبط عشان تأكد الحذف."), "error")
            return back
        delete_user_data(user_id)
        flash(_("انحذف حساب {name}.", name=name), "success")
    elif action in ("disable", "enable"):
        store().update("users", user_id, disabled=action == "disable")
        flash(_("انوقف حساب {name}.", name=name) if action == "disable" else _("رجع حساب {name} يشتغل.", name=name), "success")
    elif action == "reset":
        password = temp_password()
        store().update("users", user_id, password_hash=hash_password(password), must_change=True)
        clear_failures([f"user:{name.lower()}"])
        flash(_("كلمة المرور المؤقتة لـ {name}: {password} (انسخها الحين، ما تنعرض مرة ثانية)", name=name, password=password), "success")
    elif action == "verify":
        if not user["email"]:
            flash(_("هالحساب ما فيه إيميل."), "error")
            return back
        store().update("users", user_id, email_verified=True)
        flash(_("تأكد إيميل {name}.", name=name), "success")
    else:
        store().update("users", user_id, is_admin=action == "make_admin")
        flash(_("صار {name} مشرف.", name=name) if action == "make_admin" else _("انسحبت صلاحية المشرف من {name}.", name=name), "success")
    log_event(f"admin_{action}_user" if action not in ("disable", "enable", "delete") else
              {"disable": "admin_disable_user", "enable": "admin_enable_user", "delete": "admin_delete_user"}[action],
              name, user=admin_actor())
    return back


@app.after_request
def no_index_admin(response):
    """يضيف لصفحات المشرف هيدرز تمنع محركات البحث والتخزين المؤقت. يرجع الرد نفسه."""
    if request.path.startswith("/admin"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(404)
def not_found(error):
    """صفحة الخطأ 404 بلغة الزائر."""
    return render_template("error.html", code=404, message=_("الصفحة غير موجودة.")), 404


@app.errorhandler(400)
def bad_request(error):
    """صفحة الخطأ 400 (مثل رمز CSRF ناقص) بلغة الزائر."""
    return render_template("error.html", code=400, message=getattr(error, "description", None) or _("طلب غير صالح.")), 400


if __name__ == "__main__":
    app.run(debug=True)
