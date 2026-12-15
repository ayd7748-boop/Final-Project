"""
mock_app.py — تطبيق تجريبي لاختبار الواجهة فقط.

ملاحظة: هذا الملف قديم الآن. التطبيق الحقيقي في app.py (حسابات + CSV/قاعدة بيانات)،
والقوالب الجديدة تحتاج تسجيل الدخول والسجل، فشغّلوا app.py بدلًا منه.

يستخدم بيانات وهمية في الذاكرة (تضيع عند إعادة التشغيل)، ويوفّر نفس أسماء
الـ routes ونفس شكل البيانات الذي تتوقعه القوالب. عندما يجهز Backend عايض
الحقيقي (app.py + CSV) يكفي أن يحافظ على نفس الأسماء، وتعمل الواجهة بدون تعديل.

التشغيل:
    python mock_app.py
ثم افتح http://127.0.0.1:5000
"""
from datetime import date, timedelta

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, url_for

app = Flask(__name__)
app.secret_key = "dev-only-change-me"


def day(offset):
    """تاريخ بعد offset يوم من اليوم بصيغة YYYY-MM-DD."""
    return (date.today() + timedelta(days=offset)).isoformat()


SUBJECTS = [
    {"id": 1, "name": "الرياضيات", "color": "#3B5BDB"},
    {"id": 2, "name": "الفيزياء", "color": "#0CA678"},
    {"id": 3, "name": "اللغة الإنجليزية", "color": "#E8590C"},
    {"id": 4, "name": "البرمجة", "color": "#AE3EC9"},
]

TASKS = [
    {"id": 1, "title": "حل تمارين الفصل الثالث", "subject": "الرياضيات", "due_date": day(1), "priority": "high", "done": False},
    {"id": 2, "title": "مراجعة قوانين نيوتن", "subject": "الفيزياء", "due_date": day(3), "priority": "medium", "done": False},
    {"id": 3, "title": "كتابة فقرة عن رحلتي المفضلة", "subject": "اللغة الإنجليزية", "due_date": day(-2), "priority": "medium", "done": False},
    {"id": 4, "title": "إنهاء واجهة مشروع StudyFlow", "subject": "البرمجة", "due_date": day(0), "priority": "high", "done": False},
    {"id": 5, "title": "حفظ مفردات الوحدة الخامسة", "subject": "اللغة الإنجليزية", "due_date": day(5), "priority": "low", "done": True},
    {"id": 6, "title": "تسليم تقرير المختبر", "subject": "الفيزياء", "due_date": day(-4), "priority": "high", "done": True},
]

_next = {"task": 7, "subject": 5}


# ---------- دوال مساعدة ----------
def subjects_with_counts():
    """نفس شكل البيانات الذي سيرسله Backend الحقيقي: مواد + task_count + done_count."""
    result = []
    for s in SUBJECTS:
        mine = [t for t in TASKS if t["subject"] == s["name"]]
        result.append({**s, "task_count": len(mine), "done_count": sum(t["done"] for t in mine)})
    return result


def find_task(task_id):
    for t in TASKS:
        if t["id"] == task_id:
            return t
    abort(404)


def is_ajax():
    return request.headers.get("X-Requested-With") == "fetch"


# ---------- الصفحات ----------
@app.get("/")
def dashboard():
    total = len(TASKS)
    done = sum(t["done"] for t in TASKS)
    stats = {"subjects": len(SUBJECTS), "total": total, "done": done, "pending": total - done}

    pending = [t for t in TASKS if not t["done"]]
    pending.sort(key=lambda t: t["due_date"] or "9999-99-99")
    return render_template("dashboard.html", stats=stats, upcoming_tasks=pending[:5], subjects=subjects_with_counts())


@app.get("/subjects")
def subjects():
    return render_template("subjects.html", subjects=subjects_with_counts())


@app.get("/tasks")
def tasks():
    return render_template("tasks.html", tasks=TASKS, subjects=SUBJECTS)


# ---------- الإجراءات ----------
@app.post("/subjects/add")
def add_subject():
    name = request.form.get("name", "").strip()
    color = request.form.get("color", "#3B5BDB")
    if not name:
        flash("اكتب اسم المادة.", "error")
    elif any(s["name"] == name for s in SUBJECTS):
        flash("هذه المادة موجودة بالفعل.", "error")
    else:
        SUBJECTS.append({"id": _next["subject"], "name": name, "color": color})
        _next["subject"] += 1
        flash(f"تمت إضافة مادة «{name}».", "success")
    return redirect(url_for("subjects"))


@app.post("/subjects/<int:subject_id>/delete")
def delete_subject(subject_id):
    subject = next((s for s in SUBJECTS if s["id"] == subject_id), None)
    if subject is None:
        abort(404)
    SUBJECTS.remove(subject)
    TASKS[:] = [t for t in TASKS if t["subject"] != subject["name"]]  # تُحذف مهام المادة معها
    flash(f"تم حذف مادة «{subject['name']}» ومهامها.", "success")
    return redirect(url_for("subjects"))


@app.post("/tasks/add")
def add_task():
    title = request.form.get("title", "").strip()
    subject = request.form.get("subject", "").strip()
    priority = request.form.get("priority", "medium")
    if not title or not subject:
        flash("اكتب عنوان المهمة واختر المادة.", "error")
        return redirect(url_for("tasks"))
    if priority not in ("high", "medium", "low"):
        priority = "medium"

    TASKS.append({
        "id": _next["task"], "title": title, "subject": subject,
        "due_date": request.form.get("due_date") or "", "priority": priority, "done": False,
    })
    _next["task"] += 1
    flash("تمت إضافة المهمة.", "success")
    return redirect(url_for("tasks"))


@app.post("/tasks/<int:task_id>/toggle")
def toggle_task(task_id):
    task = find_task(task_id)
    task["done"] = not task["done"]
    if is_ajax():
        return jsonify(ok=True, done=task["done"])
    return redirect(request.referrer or url_for("tasks"))


@app.post("/tasks/<int:task_id>/delete")
def delete_task(task_id):
    TASKS.remove(find_task(task_id))
    flash("تم حذف المهمة.", "success")
    return redirect(request.referrer or url_for("tasks"))


if __name__ == "__main__":
    app.run(debug=True)
