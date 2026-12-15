"""
app.py — تطبيق StudyFlow الحقيقي (Flask).

الصفحات:
  /register , /login           إنشاء حساب وتسجيل دخول
  /                            لوحة التحكم
  /subjects                    التصنيفات (مع المجموعات والفرز)
  /tasks                       المهام
  /history                     السجل: نشاطك + المهام المنجزة
  /guide , /developers , /contact   دليل الاستخدام، المطورون، تواصل معنا
  /admin/<ADMIN_TOKEN>         صفحة سرية: كل السجلات + إحصائيات (الرابط + حساب المشرف)

التشغيل على الجهاز:
    pip install -r requirements.txt
    python app.py
البيانات تُحفظ في ملفات CSV داخل data/ ، وعلى Vercel في قاعدة Neon (انظر storage.py).
"""
import csv
import hashlib
import io
import os
import re
import secrets
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import (
    Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from storage import open_store

# ---------- الإعدادات ----------
RIYADH = timezone(timedelta(hours=3))
PRIORITIES = ("high", "medium", "low")
DEFAULT_COLOR = "#3B5BDB"
DEFAULT_GROUP = "عام"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_؀-ۿ]{3,20}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

# وصف كل نوع حدث في السجل: (النص، نوع الأيقونة)
ACTIONS = {
    "register": ("أنشأ حسابًا", "user"),
    "login": ("سجّل الدخول", "user"),
    "login_failed": ("محاولة دخول فاشلة", "warn"),
    "admin_login": ("دخل لوحة المشرف", "user"),
    "admin_login_failed": ("محاولة دخول فاشلة للوحة المشرف", "warn"),
    "logout": ("سجّل الخروج", "user"),
    "add_subject": ("أضاف تصنيفًا", "add"),
    "delete_subject": ("حذف تصنيفًا", "delete"),
    "move_subject": ("غيّر مجموعة تصنيف", "edit"),
    "add_task": ("أضاف مهمة", "add"),
    "complete_task": ("أنجز مهمة", "done"),
    "reopen_task": ("أعاد فتح مهمة", "edit"),
    "delete_task": ("حذف مهمة", "delete"),
    "contact": ("أرسل رسالة تواصل", "mail"),
}

# نفس الأحداث بصيغة المتكلم لصفحة "السجل" الخاصة بالمستخدم
MY_ACTIONS = {
    "register": "أنشأت حسابك", "login": "سجّلت الدخول", "login_failed": "محاولة دخول فاشلة لحسابك",
    "logout": "سجّلت الخروج", "add_subject": "أضفت تصنيف", "delete_subject": "حذفت تصنيف",
    "move_subject": "نقلت تصنيف", "add_task": "أضفت مهمة", "complete_task": "أنجزت مهمة",
    "reopen_task": "أعدت فتح مهمة", "delete_task": "حذفت مهمة", "contact": "أرسلت رسالة",
}

ARABIC_MONTHS = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
]


_store = None


def store():
    """قاعدة البيانات تُفتح مرة واحدة عند أول استخدام."""
    global _store
    if _store is None:
        _store = open_store()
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


app = Flask(__name__)
app.config.update(
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")),
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)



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
        return "اكتب اسم المستخدم."
    if not USERNAME_RE.match(name):
        return "اسم المستخدم من 3 إلى 20 حرفًا: حروف أو أرقام أو _ بدون مسافات."
    return None


def validate_password(password, confirm=None):
    """يرجع رسالة خطأ إذا كانت كلمة المرور ضعيفة أو غير متطابقة، أو None."""
    if len(password) < 6:
        return "كلمة المرور 6 أحرف على الأقل."
    if len(password) > 128:
        return "كلمة المرور طويلة جدًا."
    if confirm is not None and password != confirm:
        return "كلمتا المرور غير متطابقتين."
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


def clean_group(value):
    """اسم المجموعة بعد تنظيفه (40 حرفًا كحد أقصى)، أو «عام» إذا كان فارغًا."""
    value = " ".join((value or "").split())[:40]
    return value or DEFAULT_GROUP


def percent(done, total):
    """نسبة الإنجاز كعدد صحيح من 0 إلى 100."""
    if total <= 0:
        return 0
    return round(done * 100 / total)


SORTS = {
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


def day_label(day, today):
    """«اليوم» أو «أمس» أو تاريخ مثل «13 ديسمبر»."""
    if day == today:
        return "اليوم"
    if day == today - timedelta(days=1):
        return "أمس"
    text = f"{day.day} {ARABIC_MONTHS[day.month - 1]}"
    return text if day.year == today.year else f"{text} {day.year}"


def time_label(moment):
    """وقت مثل «3:05 م»."""
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'ص' if moment.hour < 12 else 'م'}"


def group_by_day(items, today):
    """يجمع عناصر لها local (وقت محلي) حسب اليوم، الأحدث أولًا: [(عنوان اليوم، [عناصر])]."""
    days = {}
    for item in items:
        days.setdefault(item["local"].date(), []).append(item)
    return [(day_label(d, today), days[d]) for d in sorted(days, reverse=True)]


def daily_counts(moments, today, days=14):
    """عدد الأحداث في كل يوم من آخر days يوم (الأقدم أولًا) لرسم الأعمدة."""
    counts = Counter(m.date() for m in moments)
    result = []
    for back in range(days - 1, -1, -1):
        d = today - timedelta(days=back)
        result.append({"day": d, "label": str(d.day), "full": day_label(d, today), "count": counts.get(d, 0)})
    top = max((r["count"] for r in result), default=0)
    for r in result:
        r["height"] = percent(r["count"], top)
    return result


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
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        g.user = store().get("users", user_id)
        if g.user is None:
            session.clear()

    if request.method == "POST":
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, "انتهت صلاحية الصفحة. حدّثها وحاول مرة ثانية.")


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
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


def is_ajax():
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
    task = store().get("tasks", task_id)
    if task is None or task["user_id"] != g.user["id"]:
        abort(404)
    return task


# ---------- الحسابات ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        error = validate_username(username) or validate_password(password, request.form.get("confirm", ""))
        if not error and any(u["username"].lower() == username.lower() for u in store().all("users")):
            error = "اسم المستخدم مأخوذ. جرّب اسمًا آخر."
        if error:
            flash(error, "error")
        else:
            user = store().add("users", {
                "username": username,
                "password_hash": generate_password_hash(password),
                "created_at": now_iso(),
            })
            was_admin = session.get("admin_ok")
            session.clear()  # جلسة جديدة بعد الدخول (حماية من سرقة الجلسة)
            if was_admin:
                session["admin_ok"] = True
            session.permanent = True
            session["user_id"] = user["id"]
            log_event("register", user=user)
            flash(f"أهلًا {username}! حسابك جاهز. ابدأ بإضافة تصنيف.", "success")
            return redirect(url_for("subjects"))
    return render_template("auth.html", mode="register", username=username)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = next((u for u in store().all("users") if u["username"].lower() == username.lower()), None)
        if user and check_password_hash(user["password_hash"], password):
            was_admin = session.get("admin_ok")
            session.clear()  # جلسة جديدة بعد الدخول (حماية من سرقة الجلسة)
            if was_admin:
                session["admin_ok"] = True
            session.permanent = True
            session["user_id"] = user["id"]
            log_event("login", user=user)
            return redirect(safe_next(request.args.get("next")))
        if user:
            log_event("login_failed", user=user)
        flash("اسم المستخدم أو كلمة المرور غير صحيحة.", "error")
    return render_template("auth.html", mode="login", username=username)


@app.post("/logout")
def logout():
    if g.user:
        log_event("logout")
    session.clear()
    flash("سجّلت الخروج. نشوفك قريب!", "success")
    return redirect(url_for("login"))


# ---------- الصفحات الرئيسية ----------
@app.get("/")
@login_required
def dashboard():
    tasks = store().all("tasks", user_id=g.user["id"])
    subjects = my_subjects()
    total = len(tasks)
    done = sum(t["done"] for t in tasks)
    stats = {"subjects": len(subjects), "total": total, "done": done, "pending": total - done}
    pending = sorted((t for t in tasks if not t["done"]), key=lambda t: t["due_date"] or "9999-99-99")
    return render_template("dashboard.html", stats=stats, upcoming_tasks=pending[:5], subjects=subjects)


@app.get("/subjects")
@login_required
def subjects():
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
        sorts=SORTS,
    )


@app.get("/tasks")
@login_required
def tasks():
    return render_template("tasks.html", tasks=store().all("tasks", user_id=g.user["id"]), subjects=my_subjects())


@app.get("/history")
@login_required
def history():
    today = local_today()
    tab = "done" if request.args.get("tab") == "done" else "activity"

    logs = store().all("logs", user_id=g.user["id"])
    activity = []
    for entry in reversed(logs[-300:]):
        moment = to_local(entry["created_at"])
        if moment:
            text = MY_ACTIONS.get(entry["action"], entry["action"])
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
    week_start = today - timedelta(days=6)
    summary = {
        "done_total": len(finished),
        "done_week": sum(1 for t in finished if t["local"].date() >= week_start),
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
    name = " ".join(request.form.get("name", "").split())[:40]
    existing = store().all("subjects", user_id=g.user["id"])
    if not name:
        flash("اكتب اسم التصنيف.", "error")
    elif any(s["name"] == name for s in existing):
        flash("هذا التصنيف موجود بالفعل.", "error")
    else:
        group = clean_group(request.form.get("group"))
        store().add("subjects", {"user_id": g.user["id"], "name": name, "group": group,
                                 "color": clean_color(request.form.get("color")), "created_at": now_iso()})
        log_event("add_subject", f"{name} ({group})")
        flash(f"تمت إضافة تصنيف «{name}» في مجموعة «{group}».", "success")
    return redirect(url_for("subjects"))


@app.post("/subjects/<int:subject_id>/group")
@login_required
def move_subject(subject_id):
    subject = store().get("subjects", subject_id)
    if subject is None or subject["user_id"] != g.user["id"]:
        abort(404)
    group = clean_group(request.form.get("group"))
    store().update("subjects", subject_id, group=group)
    log_event("move_subject", f"{subject['name']} ← {group}")
    flash(f"نقلت «{subject['name']}» إلى مجموعة «{group}».", "success")
    return redirect(request.referrer or url_for("subjects"))


@app.post("/subjects/<int:subject_id>/delete")
@login_required
def delete_subject(subject_id):
    subject = store().get("subjects", subject_id)
    if subject is None or subject["user_id"] != g.user["id"]:
        abort(404)
    store().delete("subjects", id=subject_id)
    store().delete("tasks", user_id=g.user["id"], subject=subject["name"])  # تُحذف مهامه معه
    log_event("delete_subject", subject["name"])
    flash(f"تم حذف تصنيف «{subject['name']}» ومهامه.", "success")
    return redirect(url_for("subjects"))


# ---------- إجراءات المهام ----------
@app.post("/tasks/add")
@login_required
def add_task():
    title = " ".join(request.form.get("title", "").split())[:120]
    subject = request.form.get("subject", "").strip()
    names = {s["name"] for s in store().all("subjects", user_id=g.user["id"])}
    if not title or subject not in names:
        flash("اكتب عنوان المهمة واختر التصنيف.", "error")
        return redirect(url_for("tasks"))
    store().add("tasks", {
        "user_id": g.user["id"], "title": title, "subject": subject,
        "due_date": clean_date(request.form.get("due_date")),
        "priority": clean_priority(request.form.get("priority")),
        "done": False, "created_at": now_iso(), "done_at": "",
    })
    log_event("add_task", title)
    flash("تمت إضافة المهمة.", "success")
    return redirect(url_for("tasks"))


@app.post("/tasks/<int:task_id>/toggle")
@login_required
def toggle_task(task_id):
    task = my_task(task_id)
    done = not task["done"]
    store().update("tasks", task_id, done=done, done_at=now_iso() if done else "")
    log_event("complete_task" if done else "reopen_task", task["title"])
    if is_ajax():
        return jsonify(ok=True, done=done)
    return redirect(request.referrer or url_for("tasks"))


@app.post("/tasks/<int:task_id>/delete")
@login_required
def delete_task(task_id):
    task = my_task(task_id)
    store().delete("tasks", id=task_id)
    log_event("delete_task", task["title"])
    flash("تم حذف المهمة.", "success")
    return redirect(request.referrer or url_for("tasks"))


# ---------- صفحات التذييل ----------
@app.get("/guide")
def guide():
    return render_template("guide.html")


TEAM = [
    {"slug": "rawaf", "name": "رواف عسيري", "role": "Project Leader & Python Developer",
     "items": ["قيادة الفريق وتوزيع المهام", "برمجة الوظائف الأساسية بـ Python", "الإشراف على جودة المشروع", "تجهيز العرض النهائي"]},
    {"slug": "mohammed", "name": "محمد الشهراني", "role": "Frontend Developer",
     "items": ["تصميم واجهة الموقع", "بناء لوحة التحكم وصفحات التصنيفات والمهام", "HTML وCSS وJavaScript", "تحسين تجربة المستخدم"]},
    {"slug": "ayed", "name": "عائض القحطاني", "role": "Backend & Data Developer",
     "items": ["تطوير Flask", "إدارة ملفات CSV وقاعدة البيانات", "حفظ واسترجاع البيانات", "ربط الواجهة بالوظائف والاختبارات"]},
]


def team_photo(slug):
    """مسار صورة العضو داخل static إذا وُجدت (jpg أو png أو webp)، وإلا None."""
    folder = os.path.join(app.static_folder, "img", "team")
    for ext in ("jpg", "jpeg", "png", "webp"):
        if os.path.exists(os.path.join(folder, f"{slug}.{ext}")):
            return f"img/team/{slug}.{ext}"
    return None


@app.get("/developers")
def developers():
    team = [{**member, "photo": team_photo(member["slug"])} for member in TEAM]
    return render_template("developers.html", team=team)


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        if request.form.get("website"):  # حقل مخفي: لو تعبّأ فهو برنامج آلي وليس إنسانًا
            return redirect(url_for("contact"))
        body = request.form.get("body", "").strip()
        name = " ".join(request.form.get("name", "").split())[:60]
        if len(body) < 5:
            flash("اكتب رسالتك (5 أحرف على الأقل).", "error")
            return render_template("contact.html", name=name, body=body)
        store().add("messages", {
            "user_id": g.user["id"] if g.user else 0,
            "username": g.user["username"] if g.user else "",
            "name": name, "body": body[:1000], "created_at": now_iso(),
        })
        log_event("contact", body[:60])
        flash("وصلتنا رسالتك، شكرًا لك!", "success")
        return redirect(url_for("contact"))
    return render_template("contact.html", name="", body="")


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
# نحفظ بصمة كلمة المرور فقط (scrypt)، فوجودها في الكود ما يكشف كلمة المرور.
# يمكن تغييرهما بوضع ADMIN_USERNAME و ADMIN_PASSWORD في إعدادات Vercel.
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD_HASH = (
    "scrypt:32768:8:1$itEizK2h0vNBAAPY$1eaac83c8c66d3990fd10522ecfa00e8720545f6f5d4bba98075a116"
    "ce94b656dd4eec67d4157f16b39bc348544f1afe2674eb09cb223f548c77da1c92b167c1"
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
    return check_password_hash(ADMIN_PASSWORD_HASH, password)


def admin_gate(token=None):
    """يقرر من يدخل صفحة المشرف.

    - الرابط غلط، أو بدون رابط ولا دخول مشرف: الصفحة «غير موجودة» حتى لا يُعرف أنها موجودة.
    - الرابط صحيح لكن ما سجّل دخول المشرف: نعرض نموذج دخول المشرف.
    - سجّل دخول المشرف: يرجع None وتفتح الصفحة.
    """
    if token is not None and not admin_token_ok(token):
        abort(404)
    if session.get("admin_ok"):
        return None
    if token is None:
        abort(404)
    return render_template("admin_login.html", token=token, username="")


@app.post("/admin/<token>")
def admin_login(token):
    if not admin_token_ok(token):
        abort(404)
    username = request.form.get("username", "")
    if admin_login_ok(username, request.form.get("password", "")):
        session["admin_ok"] = True
        session.permanent = True
        log_event("admin_login", username.strip()[:20])
        return redirect(url_for("admin"))
    log_event("admin_login_failed", username.strip()[:20])
    flash("اسم المشرف أو كلمة المرور غير صحيحة.", "error")
    return render_template("admin_login.html", token=token, username=username.strip()[:20]), 401


@app.get("/admin")
@app.get("/admin/<token>")
def admin(token=None):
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
    week_start = today - timedelta(days=6)
    done_tasks = sum(t["done"] for t in tasks)
    user_moments = [to_local(u["created_at"]) for u in users]

    kpis = [
        ("المستخدمون", len(users), f"+{sum(1 for m in user_moments if m and m.date() >= week_start)} هذا الأسبوع"),
        ("المهام", len(tasks), f"{done_tasks} منجزة"),
        ("نسبة الإنجاز", f"{percent(done_tasks, len(tasks))}%", "من كل المهام"),
        ("أحداث اليوم", sum(1 for e in logs if e["local"].date() == today), f"{len(logs)} حدث إجمالًا"),
        ("نشطون هذا الأسبوع", len({e["user_id"] for e in logs if e["user_id"] and e["local"].date() >= week_start}), "مستخدم سجّل نشاطًا"),
        ("الرسائل", len(messages), "من صفحة تواصل معنا"),
    ]

    by_action = Counter(e["action"] for e in logs)
    top_action = max(by_action.values(), default=0)
    actions = [{"name": ACTIONS.get(a, (a,))[0], "count": c, "width": percent(c, top_action)}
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
                     "label": ACTIONS.get(e["action"], (e["action"], "edit"))[0],
                     "kind": ACTIONS.get(e["action"], ("", "edit"))[1]})

    inbox = []
    for m in reversed(messages[-50:]):
        moment = to_local(m["created_at"])
        inbox.append({**m, "when": f"{day_label(moment.date(), today)} {time_label(moment)}" if moment else ""})

    chart = daily_counts([e["local"] for e in logs], today)
    summary_text = (
        f"إحصائيات StudyFlow — {day_label(today, today)} {today.isoformat()}\n"
        f"المستخدمون: {len(users)}\nالمهام: {len(tasks)} (منجزة {done_tasks}، نسبة {percent(done_tasks, len(tasks))}%)\n"
        f"الأحداث في آخر 14 يومًا: {sum(c['count'] for c in chart)}\nرسائل التواصل: {len(messages)}"
    )
    return render_template(
        "admin.html", kpis=kpis, chart=chart, actions=actions, top_users=top_users,
        rows=rows, total_rows=len(filtered), show_all=show_all, inbox=inbox, summary_text=summary_text,
        usernames=sorted(per_user), action_names={k: v[0] for k, v in ACTIONS.items()},
        f_user=f_user, f_action=f_action,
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
    writer.writerow(["id", "الوقت (الرياض)", "المستخدم", "الحدث", "التفاصيل"])
    for e in store().all("logs"):
        moment = to_local(e["created_at"])
        writer.writerow([e["id"], moment.strftime("%Y-%m-%d %H:%M") if moment else "", e["username"],
                         ACTIONS.get(e["action"], (e["action"],))[0], e["detail"]])
    data = "﻿" + out.getvalue()  # BOM حتى يفتحه Excel بالعربي صحيح
    return Response(data, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=studyflow-logs.csv"})


@app.after_request
def no_index_admin(response):
    if request.path.startswith("/admin"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, message="الصفحة غير موجودة."), 404


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=getattr(error, "description", "طلب غير صالح.")), 400


if __name__ == "__main__":
    app.run(debug=True)
