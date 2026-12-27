"""
test_app.py — اختبارات assert لـ StudyFlow.

لكل دالة: حالة عادية، حالة حدّية، ومدخل خاطئ (كما يطلب المنهج).
التشغيل:
    python test_app.py
تشتغل على ملفات CSV في مجلد مؤقت، فما تلمس بياناتك الحقيقية.
"""
import contextlib
import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone

os.environ.pop("DATABASE_URL", None)
os.environ.pop("POSTGRES_URL", None)
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="studyflow-test-")
os.environ["ADMIN_TOKEN"] = "test-admin-token-1234567890"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin-pass-123"

import re  # noqa: E402
import smtplib  # noqa: E402

import app as studyflow  # noqa: E402
import assistant  # noqa: E402
import i18n  # noqa: E402
import mailer  # noqa: E402
import passwords  # noqa: E402
import push  # noqa: E402
from storage import CSVStore, to_type  # noqa: E402
from translations_en import EN  # noqa: E402

# هذا الاختبار يتأكد من فحص اسم المستخدم وكلمة المرور
# يجرب حالة عادية (ayed_99)، وحالة حدّية (3 أحرف بالضبط)، ومدخل خاطئ (فيه مسافات أو فاضي)
def test_validators():
    # validate_username
    assert studyflow.validate_username("ayed_99") is None          # عادي
    assert studyflow.validate_username("abc") is None              # حدّي: 3 أحرف بالضبط
    assert studyflow.validate_username("ab") is not None           # حدّي: أقصر من المسموح
    assert studyflow.validate_username("a b c") is not None        # خاطئ: فيه مسافات
    assert studyflow.validate_username("") is not None             # خاطئ: فارغ
    # validate_password
    assert studyflow.validate_password("secret1", "secret1") is None
    assert studyflow.validate_password("123456") is None           # حدّي: 6 بالضبط
    assert studyflow.validate_password("12345") is not None        # حدّي: 5
    assert studyflow.validate_password("secret1", "other12") is not None  # غير متطابقة


def test_cleaners():
    assert studyflow.clean_color("#0CA678") == "#0CA678"
    assert studyflow.clean_color("red") == studyflow.DEFAULT_COLOR
    assert studyflow.clean_color(None) == studyflow.DEFAULT_COLOR
    assert studyflow.clean_priority("high") == "high"
    assert studyflow.clean_priority("urgent") == "medium"
    assert studyflow.clean_date("2026-12-31") == "2026-12-31"
    assert studyflow.clean_date("2026-02-30") == ""                # تاريخ غير موجود
    assert studyflow.clean_date("") == ""
    assert studyflow.clean_group("  دراسة   علمية ") == "دراسة علمية"
    assert studyflow.clean_group("") == studyflow.DEFAULT_GROUP
    assert len(studyflow.clean_group("x" * 100)) == 40
    # الوقت والمدة (الجدول)
    assert studyflow.clean_time("09:30") == "09:30"
    assert studyflow.clean_time("23:59") == "23:59"                # حدّي: آخر دقيقة
    assert studyflow.clean_time("24:00") == ""                     # خاطئ: ساعة غير موجودة
    assert studyflow.clean_time("9:30") == "" and studyflow.clean_time(None) == ""
    assert studyflow.clean_duration("45") == 45
    assert studyflow.clean_duration("2") == 5                      # حدّي: أقل مدة 5 دقائق
    assert studyflow.clean_duration("9999") == 600
    assert studyflow.clean_duration("abc") == 0 and studyflow.clean_duration("-5") == 0
    # مدة جلسة التركيز
    assert studyflow.clean_focus_minutes("25") == 25
    assert studyflow.clean_focus_minutes("1") == 1 and studyflow.clean_focus_minutes("180") == 180
    assert studyflow.clean_focus_minutes("0") is None and studyflow.clean_focus_minutes("181") is None
    assert studyflow.clean_focus_minutes("x") is None
    # البريد
    assert studyflow.clean_email(" a.b@mail.com ") == "a.b@mail.com"
    assert studyflow.clean_email("not-an-email") == "" and studyflow.clean_email("") == ""
    # بداية الأسبوع (الأحد) وترتيب المهام بالتاريخ ثم الوقت
    assert studyflow.week_start(date(2026, 12, 15)) == date(2026, 12, 13)   # الثلاثاء -> الأحد
    assert studyflow.week_start(date(2026, 12, 13)) == date(2026, 12, 13)   # حدّي: الأحد نفسه
    assert studyflow.minutes_of("14:30") == 870
    tasks = [{"due_date": "", "due_time": ""}, {"due_date": "2026-12-20", "due_time": "18:00"},
             {"due_date": "2026-12-20", "due_time": "08:00"}, {"due_date": "2026-12-20", "due_time": ""}]
    ordered = sorted(tasks, key=studyflow.task_sort_key)
    assert [t["due_time"] for t in ordered] == ["08:00", "18:00", "", ""] and ordered[-1]["due_date"] == ""


def test_percent_and_sorting():
    assert studyflow.percent(1, 4) == 25
    assert studyflow.percent(0, 0) == 0                            # حدّي: لا مهام
    assert studyflow.percent(3, 3) == 100
    subjects = [
        {"id": 1, "name": "ب", "percent": 50, "group": "دراسة"},
        {"id": 2, "name": "أ", "percent": 90, "group": "عام"},
        {"id": 3, "name": "ج", "percent": 10, "group": "دراسة"},
    ]
    assert [s["name"] for s in studyflow.sort_subjects(subjects, "name")] == ["أ", "ب", "ج"]
    assert [s["id"] for s in studyflow.sort_subjects(subjects, "progress")] == [2, 1, 3]
    assert [s["id"] for s in studyflow.sort_subjects(subjects, "least")] == [3, 1, 2]
    assert [s["id"] for s in studyflow.sort_subjects(subjects, "newest")] == [3, 2, 1]
    assert [s["id"] for s in studyflow.sort_subjects(subjects, "???")] == [2, 1, 3]  # مدخل خاطئ: بالاسم
    groups = studyflow.group_subjects(subjects)
    assert [name for name, _ in groups] == ["دراسة", "عام"]         # «عام» دائمًا آخر شي
    assert studyflow.group_subjects([]) == []


def test_days():
    today = date(2026, 12, 15)
    assert studyflow.day_label(today, today) == "اليوم"
    assert studyflow.day_label(today - timedelta(days=1), today) == "أمس"
    assert studyflow.day_label(date(2026, 12, 1), today) == "1 ديسمبر"
    assert studyflow.day_label(date(2025, 1, 3), today) == "3 يناير 2025"
    assert studyflow.streak({today, today - timedelta(days=1), today - timedelta(days=2)}, today) == 3
    assert studyflow.streak({today - timedelta(days=1)}, today) == 1  # أمس يكفي لاستمرار السلسلة
    assert studyflow.streak(set(), today) == 0
    moments = [datetime(2026, 12, 15, 10), datetime(2026, 12, 15, 11), datetime(2026, 12, 14, 9)]
    counts = studyflow.daily_counts(moments, today, days=3)
    assert [c["count"] for c in counts] == [0, 1, 2]
    assert counts[-1]["height"] == 100 and counts[0]["height"] == 0
    assert studyflow.time_label(datetime(2026, 1, 1, 0, 5)) == "12:05 ص"
    assert studyflow.time_label(datetime(2026, 1, 1, 15, 30)) == "3:30 م"
    weighted = studyflow.daily_counts(moments, today, days=3, weights=[25, 5, 10])
    assert [c["count"] for c in weighted] == [0, 10, 30]           # دقائق التركيز بدل عدد الأحداث


def test_i18n():
    # كل نص داخل _() في القوالب و app.py له ترجمة إنجليزية
    pattern = re.compile(r"""_\(\s*(['"])(.*?)(?<!\\)\1""", re.S)
    files = [os.path.join("templates", f) for f in os.listdir("templates") if f.endswith(".html")] + ["app.py", "assistant.py"]
    keys = {m.group(2) for f in files for m in pattern.finditer(open(f, encoding="utf-8").read())}
    keys |= {label for label, _kind in studyflow.ACTIONS.values()} | set(studyflow.MY_ACTIONS.values())
    keys |= set(studyflow.SORTS.values()) | set(studyflow.JS_STRINGS) | {studyflow.DEFAULT_GROUP}
    keys |= set(assistant.SUGGESTED_QUESTIONS) | set(assistant.GUEST_QUESTIONS)
    keys |= {badge[part] for badge in studyflow.BADGES for part in ("name", "desc")}
    keys |= {item for member in studyflow.TEAM for item in member["items"]}
    missing = sorted(k for k in keys if k not in EN)
    assert not missing, f"نصوص بدون ترجمة: {missing}"
    assert len(keys) > 300
    # القيم مثل {name} موجودة في الترجمة بنفس الأسماء
    for ar, en in EN.items():
        assert set(re.findall(r"{(\w+)}", ar)) == set(re.findall(r"{(\w+)}", en)), ar

    with studyflow.app.test_request_context("/"):
        from flask import g
        g.lang = "en"
        assert i18n._("المهام") == "Tasks"
        assert i18n._("أهلًا {name}", name="Sara") == "Hi Sara"
        assert i18n._("نص بدون ترجمة") == "نص بدون ترجمة"          # بدون ترجمة: يرجع العربي
        assert i18n.day_label(date(2026, 12, 1), date(2026, 12, 15)) == "1 Dec"
        assert i18n.time_label(datetime(2026, 1, 1, 15, 30)) == "3:30 PM"
        assert i18n.count_label(1) == "1 task" and i18n.count_label(3, "minute") == "3 minutes"
        g.lang = "ar"
        assert i18n._("المهام") == "المهام"
        assert i18n.count_label(1) == "مهمة واحدة" and i18n.count_label(2) == "مهمتان"
        assert i18n.count_label(5) == "5 مهام" and i18n.count_label(11) == "11 مهمة"
        assert i18n.count_label(0) == "0 مهام"                     # حدّي: صفر
    assert i18n.pick_lang("en") == "en"
    assert i18n.pick_lang("fr") == "ar"                            # لغة غير مدعومة -> العربية
    assert i18n.pick_lang(None) == "ar"


def raises(fn, *args):
    """يرجع True إذا رفعت الدالة fn خطأ مع المدخلات args (لاختبارات المدخل الخاطئ)."""
    try:
        fn(*args)
    except Exception:
        return True
    return False


def test_helpers():
    # clock_label: «14:30» -> وقت مقروء
    assert studyflow.clock_label("14:30") == "2:30 م"
    assert studyflow.clock_label("00:00") == "12:00 ص"              # حدّي: منتصف الليل
    assert studyflow.clock_label("25:00") == "" and studyflow.clock_label(None) == ""
    # group_label: «عام» تُترجم، والباقي كما هو
    assert studyflow.group_label("دراسة") == "دراسة"
    assert studyflow.group_label(studyflow.DEFAULT_GROUP) == "عام"
    assert studyflow.group_label("") == ""                         # مدخل فاضي: يرجع كما هو
    # now_iso و to_local
    now = studyflow.now_iso()
    assert now.endswith("+00:00") and studyflow.to_local(now) is not None
    assert studyflow.to_local("2026-12-15T21:00:00+00:00").day == 16  # حدّي: بعد منتصف الليل بالرياض
    assert studyflow.to_local("غلط") is None and studyflow.to_local(None) is None
    # group_by_day: الأحدث أولًا
    today = date(2026, 12, 15)
    items = [{"local": datetime(2026, 12, 14, 9)}, {"local": datetime(2026, 12, 15, 8)}, {"local": datetime(2026, 12, 15, 9)}]
    days = studyflow.group_by_day(items, today)
    assert [label for label, _x in days] == ["اليوم", "أمس"] and len(days[0][1]) == 2
    assert studyflow.group_by_day([], today) == []
    assert raises(studyflow.group_by_day, [{"local": "مو تاريخ"}], today)
    # minutes_of و week_start: مدخل خاطئ
    assert studyflow.minutes_of("00:00") == 0
    assert raises(studyflow.minutes_of, "غلط")
    assert raises(studyflow.week_start, "2026-12-15")              # نص بدل تاريخ
    assert studyflow.task_sort_key({"due_date": "", "due_time": ""}) == ("9999-99-99", "99:99")
    # i18n: أسماء الأيام والشهور
    assert i18n.weekday_name(date(2026, 12, 15)) == "الثلاثاء"
    assert i18n.month_name(1) == "يناير" and i18n.month_name(12) == "ديسمبر"   # حدّي: أول وآخر شهر
    assert raises(i18n.month_name, 13)
    assert i18n.current_lang() == "ar"                              # خارج الطلبات: العربية
    assert i18n.gettext("{n} منجزة", n=3) == "3 منجزة"
    # storage: normalize و matches
    from storage import matches, normalize
    row = normalize("tasks", {"id": "4", "done": "True", "extra": "x"})
    assert row["id"] == 4 and row["done"] is True and "extra" not in row and row["title"] == ""
    assert normalize("tasks", {})["duration"] == 0                   # حدّي: صف فاضي
    assert raises(normalize, "جدول_مو_موجود", {})
    assert matches({"a": 1}, {}) and not matches({}, {"a": 1})
    # team_photo: صورة موجودة، وعضو بدون صورة، واسم فاضي
    assert studyflow.team_photo("mohammed") == "img/team/mohammed.jpg"
    assert studyflow.team_photo("rawaf") == "img/team/rawaf.jpg"
    assert studyflow.team_photo("nobody") is None and studyflow.team_photo("") is None

    with studyflow.app.test_request_context("/x?next=/tasks", headers={"X-Requested-With": "fetch"}):
        assert studyflow.is_ajax()
        assert studyflow.safe_next("/tasks") == "/tasks"
        assert studyflow.safe_next("/") == "/"                        # حدّي: الرئيسية
        assert studyflow.safe_next("https://evil.com") == "/" and studyflow.safe_next("//evil.com") == "/"
        assert studyflow.safe_next(None) == "/"
    with studyflow.app.test_request_context("/"):
        assert not studyflow.is_ajax()
        from flask import g
        g.lang = "en"
        assert studyflow.clock_label("14:30") == "2:30 PM" and studyflow.group_label("عام") == "General"
        assert i18n.weekday_name(date(2026, 12, 15)) == "Tue" and i18n.month_name(12) == "Dec"
        g.lang = "xx"                                                # لغة غلط: يرجع النص العربي
        assert i18n.gettext("المهام") == "المهام"


def make_task(i, title, due="", time="", priority="medium", done=False, duration=0, subject="رياضيات", done_local=None):
    """مهمة وهمية للاختبار."""
    return {"id": i, "title": title, "subject": subject, "due_date": due, "due_time": time, "duration": duration,
            "priority": priority, "done": done, "done_local": done_local}


def test_assistant():
    now = datetime(2026, 12, 15, 14, 7)                              # الثلاثاء 2:07 م
    today = now.date()
    d = lambda k: (today + timedelta(days=k)).isoformat()            # noqa: E731
    # أدوات صغيرة
    assert assistant.normalize_text("وش أسوّي الحين؟") == "وش اسوي الحين"
    assert assistant.normalize_text("  ") == "" and assistant.normalize_text(None) == ""
    assert assistant.minutes_of_day("14:30") == 870 and assistant.minutes_of_day("00:00") == 0
    assert assistant.minutes_of_day("24:00") is None and assistant.minutes_of_day("") is None
    assert assistant.clock(870) == "2:30 م" and assistant.clock(0) == "12:00 ص"
    assert assistant.hhmm(870) == "14:30" and assistant.hhmm(0) == "00:00" and assistant.hhmm(24 * 60) == "00:00"
    assert assistant.due_day(make_task(1, "x", "2026-12-20")) == date(2026, 12, 20)
    assert assistant.due_day(make_task(1, "x", "")) is None and assistant.due_day(make_task(1, "x", "غلط")) is None
    assert assistant.task_minutes(make_task(1, "x", duration=90)) == 90
    assert assistant.task_minutes(make_task(1, "x", priority="high")) == 60
    assert assistant.task_minutes(make_task(1, "x", priority="???")) == 45   # أولوية غلط: الافتراضي
    assert assistant.pending([make_task(1, "a", done=True), make_task(2, "b")])[0]["id"] == 2
    assert assistant.pending([]) == []

    # الأولوية: المتأخرة > اليوم > بكرة > بدون موعد
    late = make_task(1, "متأخرة", d(-2), priority="low")
    soon = make_task(2, "اليوم بعد ساعة", d(0), "15:00")
    tomorrow = make_task(3, "بكرة", d(1), priority="high")
    free = make_task(4, "بدون موعد", priority="high")
    finished = make_task(5, "منجزة", d(0), done=True)
    tasks = [free, tomorrow, soon, late, finished]
    assert assistant.task_score(finished, now) is None
    assert assistant.task_score(late, now) > assistant.task_score(soon, now) > assistant.task_score(tomorrow, now) > assistant.task_score(free, now)
    assert assistant.task_score(make_task(9, "x", d(0), "14:07"), now) == 20 + 60 + 25   # حدّي: تبدأ الحين
    assert assistant.task_score(make_task(9, "x", "غلط"), now) == 20                      # تاريخ غلط = بدون موعد
    assert [t["id"] for t in assistant.ranked(tasks, now)] == [1, 2, 3, 4]
    assert assistant.score_reason(late, now) == "متأخرة يومين."
    assert assistant.score_reason(soon, now) == "موعدها اليوم الساعة 3:00 م."
    assert assistant.score_reason(make_task(9, "x", d(0), "09:00"), now) == "كان موعدها اليوم الساعة 9:00 ص وفات."
    assert assistant.score_reason(free, now) == "أولويتها عالية."
    assert assistant.score_reason(make_task(9, "x", d(5)), now) == "موعد تسليمها بعد 5 أيام."

    # الاقتراح
    s = assistant.suggest_next(tasks, now)
    assert s["task"] is late and s["soon"] is soon                   # يقترح المتأخرة وينبه على اللي بعد ساعة
    assert assistant.suggest_next([finished], now) is None and assistant.suggest_next([], now) is None
    assert assistant.upcoming_timed([soon], now, within=30) is None  # حدّي: بعد 53 دقيقة > 30

    # الخطة
    busy = assistant.busy_slots([soon, late], today)
    assert busy == [(900, 945, soon)]
    assert assistant.first_free(850, 60, busy) == 955                 # تتعارض -> بعد المهمة + راحة
    assert assistant.first_free(840, 60, busy) == 840                 # حدّي: تخلص 3:00 بالضبط قبلها
    plan = assistant.plan_day(tasks, now)
    new = [i for i in plan["items"] if not i["fixed"]]
    assert plan["day"] == today and [i["task"]["id"] for i in new] == [1, 3, 4]
    old_time = make_task(7, "متأخرة بوقت قديم", d(-1), "09:00")
    assert any(i["task"] is old_time and not i["fixed"] for i in assistant.plan_day([old_time], now)["items"])
    assert new[0]["start"] == 14 * 60 + 15                            # أقرب ربع ساعة بعد 2:07
    for a, b in zip(plan["items"], plan["items"][1:]):
        assert a["end"] <= b["start"]                                 # ما فيه تعارض
    late_night = assistant.plan_day(tasks, datetime(2026, 12, 15, 21, 30))
    assert late_night["day"] == today + timedelta(days=1)             # حدّي: باقي أقل من ساعة -> بكرة
    assert assistant.plan_day([], now)["items"] == []
    short = assistant.plan_day([make_task(i, str(i), d(0), duration=300) for i in range(1, 5)], now, day_end=20 * 60)
    assert short["left"] >= 2                                         # ما يكفي الوقت لكلها

    # الملاحظات
    sessions = [{"minutes": 25, "local": datetime(2026, 12, 14, 20, 0)}, {"minutes": 50, "local": datetime(2026, 12, 15, 9, 0)}]
    assert assistant.best_focus_hour(sessions) == 9 and assistant.best_focus_hour([]) is None
    notes = assistant.insights(tasks, sessions, now)
    assert 1 <= len(notes) <= 5 and any(kind == "warn" for kind, _t in notes)   # فيه متأخرة
    assert assistant.insights([], [], now) == [("info", "ما عندك مهام بعد. أضف مهامك وأنا أحللها لك.")]
    done_all = [make_task(i, "x", done=True, done_local=datetime(2026, 12, 14, 10)) for i in range(5)]
    assert assistant.insights(done_all, [], now)[0][0] == "good"

    # فهم السؤال
    subjects = ["الرياضيات"]
    cases = {
        "وش أسوي الحين؟": ("next", None), "What should I do now?": ("next", None),
        "رتب لي يومي": ("plan", None), "plan my day": ("plan", None),
        "وش المتأخر؟": ("overdue", None), "وش عندي اليوم": ("today", None), "وش عندي بكرة": ("tomorrow", None),
        "كم باقي لي؟": ("progress", None), "عطني نصايح": ("tips", None), "كم ركزت": ("focus", None),
        "كيف أضيف مهمة؟": ("help", "task"), "كيف أستخدم المؤقت": ("help", "focus"), "كيف": ("help", None),
        "وش باقي في الرياضيات": ("subject", "الرياضيات"), "هلا": ("greeting", None), "شكرا": ("thanks", None),
        "": ("empty", None), "asdf qwer": ("unknown", None), "this is high": ("unknown", None),
    }
    for question, expected in cases.items():
        assert assistant.detect_intent(question, subjects) == expected, question
    assert assistant.has_word("وش المتاخر", "متاخر") and not assistant.has_word("high", "hi")

    # الرد
    data = {"tasks": tasks, "focus": sessions, "subjects": [{"name": "رياضيات"}], "now": now}
    r = assistant.answer("وش أسوي الحين؟", data)
    assert "«متأخرة»" in r["text"] and "«اليوم بعد ساعة»" in r["text"] and r["links"][0][0] == "focus"
    r = assistant.answer("وش عندي اليوم", data)
    assert [x["task"]["id"] for x in r["tasks"]] == [2] and "مهمة واحدة" in r["text"]
    assert assistant.answer("وش المتأخر", data)["tasks"][0]["task"] is late
    assert assistant.answer("رتب لي يومي", data)["plan"]["items"]
    assert "4 مهام" in assistant.answer("كم باقي لي", data)["text"]
    assert assistant.answer("عطني نصايح", data)["notes"]
    assert assistant.answer("رياضيات", data)["tasks"]                 # سؤال باسم التصنيف
    assert "ما فهمت" in assistant.answer("asdf", data)["text"]
    empty = {"tasks": [], "focus": [], "subjects": [], "now": now}
    assert "ما عندك مهام باقية" in assistant.answer("وش أسوي الحين", empty)["text"]
    assert assistant.task_line(soon, today) == "رياضيات · اليوم · 3:00 م"
    assert assistant.tasks_on(tasks, today) == [soon]
    assert assistant.help_answer("password")[1][0][0] == "forgot" and assistant.help_answer(None)[1]
    assert len(assistant.suggested_questions()) == len(assistant.SUGGESTED_QUESTIONS)
    assert len(assistant.suggested_questions(guest=True)) == len(assistant.GUEST_QUESTIONS)
    # روابط الشرح توصل للرد (كانت تضيع قبل)
    assert assistant.answer("كيف أضيف مهمة", data)["links"][0][0] == "tasks"
    assert assistant.answer("هل الموقع مجاني؟", data)["links"] == []                 # المسجّل ما نقول له سجّل
    # مواضيع الموقع: أي أحد يسأل عنها
    assert assistant.site_topic("هل الموقع مجاني؟") == "free"
    assert assistant.site_topic("وش هي مجموعات الدراسة") == "groups"           # مو التصنيفات
    assert assistant.site_topic("كيف أضيف تصنيف") == "category"
    assert assistant.site_topic("نسيت كلمة المرور") == "password"
    assert assistant.site_topic("asdf") is None and assistant.site_topic("") is None
    # الزائر بدون حساب
    g1 = assistant.guest_answer("وش هو StudyFlow؟")
    assert "StudyFlow" in g1["text"] and g1["links"][0][0] == "register"
    g2 = assistant.guest_answer("وش عندي اليوم")                                # يحتاج مهامه -> سجّل
    assert "حساب" in g2["text"] and [l[0] for l in g2["links"]] == ["register", "login"]
    assert "مؤقت التركيز" in assistant.guest_answer("مؤقت التركيز")["text"]     # يشرح بدون ما يطلب بيانات
    assert assistant.guest_answer("هلا")["links"][0][0] == "ask"
    assert "ما فهمت" in assistant.guest_answer("asdf")["text"]
    assert "اسألني" in assistant.guest_answer("  ")["text"]
    assert assistant.reply("x") == {"text": "x", "tasks": [], "links": [], "notes": [], "plan": None}


def test_passwords():
    # المعادلة نفسها: مثال رسمي من RFC 7914 (PBKDF2-HMAC-SHA256, P="passwd", S="salt", c=1)
    official = "55ac046e56e3089fec1691c22544b605f94185216dde0465e68b9d57c20dacbc"
    assert passwords.pbkdf2_sha256(b"passwd", b"salt", 1).hex() == official
    # نسخة Python العادية (مثل Cloudflare) تعطي نفس نتيجة الدالة الجاهزة
    native = passwords.pbkdf2_sha256(b"secret123", b"salt", 1000)
    saved = passwords.hashlib.pbkdf2_hmac
    try:
        del passwords.hashlib.pbkdf2_hmac
        assert not hasattr(passwords.hashlib, "pbkdf2_hmac")
        assert passwords.pbkdf2_sha256(b"secret123", b"salt", 1000) == native
        assert passwords.pbkdf2_sha256(b"x" * 100, b"salt", 2) == saved("sha256", b"x" * 100, b"salt", 2)  # حدّي: مفتاح أطول من 64
    finally:
        passwords.hashlib.pbkdf2_hmac = saved
    assert raises(passwords.pbkdf2_sha256, b"a", b"b", 0)            # خاطئ: صفر تكرار

    stored = passwords.hash_password("secret1", iterations=1000)
    assert stored.startswith("pbkdf2:sha256:1000$") and stored.count("$") == 2
    assert passwords.check_password(stored, "secret1")
    assert not passwords.check_password(stored, "secret2") and not passwords.check_password(stored, "")
    assert passwords.hash_password("secret1", 1000) != stored         # ملح مختلف كل مرة
    assert passwords.check_password(passwords.hash_password("123456", 1), "123456")   # حدّي: تكرار واحد
    # بصمات werkzeug القديمة (scrypt و pbkdf2) تنقبل بعد
    from werkzeug.security import generate_password_hash
    assert passwords.check_password(generate_password_hash("secret1"), "secret1")
    assert passwords.check_password(generate_password_hash("secret1", "pbkdf2:sha256:2000"), "secret1")
    # بصمة غلط أو ناقصة: False بدون خطأ
    for bad in ("", "abc", None, "md5$x$y", "pbkdf2:sha256:zz$salt$00", "pbkdf2:sha256:0$salt$00"):
        assert passwords.check_password(bad, "secret1") is False


def test_mailer():
    message = {"name": "سارة", "username": "sara", "email": "sara@mail.com", "body": "اقتراح", "created_at": "x"}
    saved = {k: os.environ.pop(k, None) for k in ("MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_TO")}
    try:
        assert mailer.mail_settings() is None
        assert mailer.send_contact_email(message) is False          # بدون إعداد: ما يرسل ولا يتعطل
        assert message["email_error"] == "not_configured"
        os.environ["MAIL_USERNAME"] = "site@gmail.com"
        os.environ["MAIL_PASSWORD"] = "abcd efgh ijkl mnop\n"                  # حدّي: مسافات وسطر زايد
        assert mailer.mail_settings() == ("site@gmail.com", "abcdefghijklmnop", "site@gmail.com")
        email = mailer.build_contact_email(message, "site@gmail.com", "site@gmail.com")
        assert email["Reply-To"] == "sara@mail.com" and "سارة" in email["Subject"]
        assert "اقتراح" in email.get_content()

        sent = []

        class FakeSMTP:  # بدل Gmail الحقيقي
            def __init__(self, *args, **kwargs): pass
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def login(self, user, password): sent.append(("login", user, password))
            def send_message(self, msg, **kwargs): sent.append(("send", msg["To"]))

        class BrokenSMTP(FakeSMTP):
            def login(self, user, password): raise smtplib.SMTPAuthenticationError(535, b"bad")

        real = smtplib.SMTP_SSL
        try:
            smtplib.SMTP_SSL = FakeSMTP
            assert mailer.send_contact_email(message) is True
            assert sent == [("login", "site@gmail.com", "abcdefghijklmnop"), ("send", "site@gmail.com")]
            smtplib.SMTP_SSL = BrokenSMTP
            assert mailer.send_contact_email(message) is False      # كلمة مرور غلط: يرجع False بدون خطأ
            assert message["email_error"] == "auth"
        finally:
            smtplib.SMTP_SSL = real
        # طريقة إرسال بديلة (مثل Cloudflare): mailer.SEND تنبدل
        calls = []
        original = mailer.SEND
        try:
            mailer.SEND = lambda sender, password, to, email: calls.append((sender, to, email["Subject"]))
            assert mailer.send_contact_email(message) is True and calls[0][:2] == ("site@gmail.com", "site@gmail.com")

            def broken(*args):
                raise RuntimeError("connection lost")
            mailer.SEND = broken
            assert mailer.send_contact_email(message) is False and message["email_error"] == "other"
        finally:
            mailer.SEND = original
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def test_admin_token():
    assert studyflow.admin_token_ok("test-admin-token-1234567890")
    assert not studyflow.admin_token_ok("wrong")
    assert not studyflow.admin_token_ok("")
    saved = os.environ.pop("ADMIN_TOKEN")
    try:  # بدون ADMIN_TOKEN: نقارن ببصمة الرابط المحفوظة في الكود
        assert not studyflow.admin_token_ok("test-admin-token-1234567890")
        assert not studyflow.admin_token_ok("x" * 32)
    finally:
        os.environ["ADMIN_TOKEN"] = saved



def test_admin_login():
    assert studyflow.admin_login_ok("admin", "admin-pass-123")
    assert studyflow.admin_login_ok(" Admin ", "admin-pass-123")     # حدّي: مسافات وحروف كبيرة
    assert not studyflow.admin_login_ok("admin", "wrong")
    assert not studyflow.admin_login_ok("", "")
    assert not studyflow.admin_login_ok("tester", "admin-pass-123")


def test_csv_store():
    store = CSVStore(tempfile.mkdtemp())
    row = store.add("tasks", {"user_id": 1, "title": "اختبار", "done": True})
    assert row["id"] == 1 and row["done"] is True
    assert store.all("tasks", user_id=1)[0]["title"] == "اختبار"   # يُقرأ من الملف بنفس النوع
    assert store.all("tasks", user_id=2) == []
    store.update("tasks", 1, done=False)
    assert store.get("tasks", 1)["done"] is False
    assert store.update("tasks", 99, done=True) is None             # صف غير موجود
    assert store.delete("tasks", id=1) == 1
    assert store.get("tasks", 1) is None
    assert to_type("x", int) == 0


def client_with_csrf():
    client = studyflow.app.test_client()
    with client.session_transaction() as sess:
        sess["csrf"] = "t"
    return client


def post(client, url, **data):
    """يرسل نموذجًا مع رمز CSRF (التسجيل والدخول يمسحان الجلسة، فنعيد الرمز كل مرة)."""
    with client.session_transaction() as sess:
        sess["csrf"] = "t"
    return client.post(url, data={"csrf_token": "t", **data})


def signup(client, username, password="secret1"):
    """ينشئ حساب بإيميل ويعتبره مؤكّد (عشان باقي الاختبارات ما تحتاج الرمز)."""
    r = post(client, "/register", username=username, email=f"{username.lower()}@example.com",
             password=password, confirm=password)
    user = studyflow.store().all("users", username=username)[0]
    studyflow.store().update("users", user["id"], email_verified=True)
    return r


@contextlib.contextmanager
def mailbox():
    """يلتقط الإيميلات بدل ما ترسل فعلًا: كل إيميل = (المستلم، العنوان، النص)."""
    sent, original = [], mailer.SEND
    saved = {k: os.environ.pop(k, None) for k in ("MAIL_USERNAME", "MAIL_PASSWORD")}
    os.environ["MAIL_USERNAME"], os.environ["MAIL_PASSWORD"] = "site@gmail.com", "app-pass"
    mailer.SEND = lambda sender, password, to, email: sent.append((to, email["Subject"], email.get_content()))
    try:
        yield sent
    finally:
        mailer.SEND = original
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def test_full_flow():
    c = client_with_csrf()
    landing = c.get("/")                                            # الزائر يشوف صفحة التعريف
    assert landing.status_code == 200 and 'id="scene"' in landing.get_data(as_text=True)
    assert c.get("/tasks").status_code == 302                       # الصفحات الخاصة تحتاج دخول
    assert c.get("/schedule").status_code == 302 and c.get("/focus").status_code == 302
    assert c.post("/register", data={"username": "x"}).status_code == 400  # بدون رمز CSRF

    # تغيير اللغة
    r = c.get("/lang/en?next=/guide")
    assert r.status_code == 302 and r.headers["Location"].endswith("/guide") and "lang=en" in r.headers["Set-Cookie"]
    page = c.get("/guide").get_data(as_text=True)
    assert 'lang="en" dir="ltr"' in page and "User guide" in page
    assert "Organize your day." in c.get("/").get_data(as_text=True)
    assert c.get("/lang/xx").status_code == 404
    r = c.get("/lang/ar?next=//evil.com")
    assert r.headers["Location"] == "/"                              # ما نحوّل لموقع خارجي
    assert 'lang="ar" dir="rtl"' in c.get("/guide").get_data(as_text=True)

    r = signup(c, "tester")
    assert r.status_code == 302
    dup = client_with_csrf()
    r = post(dup, "/register", username="TESTER", email="new@example.com", password="secret1", confirm="secret1")
    assert "مأخوذ" in r.get_data(as_text=True)                     # نفس الاسم بحروف كبيرة مرفوض

    post(c, "/subjects/add", name="الرياضيات", group="دراسة", color="#3B5BDB")
    post(c, "/subjects/add", name="تقرير الشغل", group="عمل", color="#E8590C")
    post(c, "/subjects/add", name="الرياضيات", group="دراسة")      # مكرر: يُرفض
    store = studyflow.store()
    user = store.all("users", username="tester")[0]
    mine = store.all("subjects", user_id=user["id"])
    assert len(mine) == 2

    post(c, "/tasks/add", title="حل التمارين", subject="الرياضيات", due_date="2026-12-20", priority="high")
    post(c, "/tasks/add", title="مهمة لتصنيف غير موجود", subject="لا يوجد")  # تُرفض
    tasks = store.all("tasks", user_id=user["id"])
    assert len(tasks) == 1

    # مهام بوقت للجدول
    week_day = studyflow.week_start(studyflow.local_today()) + timedelta(days=2)
    post(c, "/tasks/add", title="مذاكرة", subject="الرياضيات", due_date=week_day.isoformat(),
         due_time="16:30", duration="90", priority="medium", next="/schedule")
    post(c, "/tasks/add", title="وقت بدون تاريخ", subject="الرياضيات", due_time="10:00", duration="30")
    timed = store.all("tasks", user_id=user["id"], title="مذاكرة")[0]
    assert timed["due_time"] == "16:30" and timed["duration"] == 90
    no_date = store.all("tasks", user_id=user["id"], title="وقت بدون تاريخ")[0]
    assert no_date["due_time"] == "" and no_date["duration"] == 0    # الوقت يحتاج تاريخ
    page = c.get("/schedule").get_data(as_text=True)
    assert "مذاكرة" in page and "4:30 م" in page and "--top: 630" in page  # 16:30 - 6:00 = 630 دقيقة
    other_week = (week_day + timedelta(days=7)).isoformat()
    assert "مذاكرة" not in c.get(f"/schedule?week={other_week}").get_data(as_text=True)
    assert c.get("/schedule?week=garbage").status_code == 200        # تاريخ غلط: هذا الأسبوع

    # مؤقت التركيز
    focus_page = c.get(f"/focus?task={timed['id']}").get_data(as_text=True)
    assert f'value="{timed["id"]}" selected' in focus_page
    r = c.post("/focus/log", data={"minutes": "25", "task_id": str(timed["id"])},
               headers={"X-Requested-With": "fetch", "X-CSRF-Token": "t"})
    assert r.status_code == 200 and r.get_json() == {"ok": True, "minutes": 25}
    assert c.post("/focus/log", data={"minutes": "0"}, headers={"X-Requested-With": "fetch", "X-CSRF-Token": "t"}).status_code == 400
    post(c, "/focus/log", minutes="10", task_id="99999")             # مهمة مو له: تنحفظ بدون مهمة
    sessions = store.all("focus", user_id=user["id"])
    assert [s["minutes"] for s in sessions] == [25, 10]
    assert sessions[0]["task_title"] == "مذاكرة" and sessions[1]["task_id"] == 0
    assert "35" in c.get("/").get_data(as_text=True)                 # تركيز اليوم في لوحة التحكم
    assert "أنهيت جلسة تركيز" in c.get("/history").get_data(as_text=True)

    # المساعد الذكي
    r = c.get("/assistant")                                                   # الصفحة القديمة: تفتح الدائرة
    assert r.status_code == 302 and r.headers["Location"].endswith("/#assistant")
    page = c.get("/tasks").get_data(as_text=True)
    assert 'id="ai-bubble"' in page and "وش أسوي الحين؟" in page             # الدائرة في كل الصفحات بأسئلة المستخدم
    mine = c.get("/assistant/ask?q=وش أسوي الحين؟").get_json()["html"]
    assert "أقترح تبدأ في" in mine and "/register" not in mine               # المسجّل: اقتراح من مهامه
    r = c.get("/assistant/ask?q=" + "وش عندي اليوم", headers={"X-Requested-With": "fetch"})
    assert r.status_code == 200 and r.get_json()["ok"] and "msg-bot" in r.get_json()["html"]
    assert "&lt;script&gt;" in c.get("/assistant/ask?q=<script>").get_json()["html"]   # السؤال محمي من HTML
    guest = studyflow.app.test_client()                                       # زائر: يسأل عن الموقع بدون حساب
    landing = guest.get("/").get_data(as_text=True)
    assert 'id="ai-bubble"' in landing and "هل الموقع مجاني؟" in landing
    assert "مجاني" in guest.get("/assistant/ask?q=هل الموقع مجاني؟").get_json()["html"]
    secret = guest.get("/assistant/ask?q=وش عندي اليوم").get_json()["html"]
    assert "مذاكرة" not in secret and "/register" in secret                   # ما يشوف مهام أحد
    assert "المساعد يقترح" in c.get("/").get_data(as_text=True)
    post(c, "/tasks/add", title="مراجعة سريعة", subject="الرياضيات", due_date=studyflow.local_today().isoformat(), priority="high")
    quick = store.all("tasks", user_id=user["id"], title="مراجعة سريعة")[0]
    today_iso = studyflow.local_today().isoformat()
    r = post(c, "/assistant/plan", day=today_iso, task_id=str(quick["id"]), start="23:00", end="23:45")
    assert r.status_code == 302 and "/schedule" in r.headers["Location"]
    quick = store.get("tasks", quick["id"])
    assert quick["due_time"] == "23:00" and quick["duration"] == 45
    before = dict(quick)
    post(c, "/assistant/plan", day=today_iso, task_id=str(quick["id"]), start="08:00", end="09:00")
    assert store.get("tasks", quick["id"])["due_time"] == "23:00"       # لها وقت أصلًا: ما تتغير
    post(c, "/assistant/plan", day="2020-01-01", task_id=str(quick["id"]), start="08:00", end="09:00")
    intruder = client_with_csrf()
    signup(intruder, "intruder")
    post(intruder, "/assistant/plan", day=today_iso, task_id=str(timed["id"]), start="08:00", end="09:00")  # مهمة غيره
    assert store.get("tasks", timed["id"])["due_time"] == "16:30" and store.get("tasks", quick["id"]) == before
    post(c, "/tasks/add", title="بدون وقت", subject="الرياضيات", priority="low")
    loose = store.all("tasks", user_id=user["id"], title="بدون وقت")[0]
    post(c, "/assistant/plan", day=today_iso, task_id=str(loose["id"]), start="10:00", end="09:00")  # نهاية قبل البداية
    post(c, "/assistant/plan", day=today_iso, task_id="abc", start="10:00", end="11:00")
    assert store.get("tasks", loose["id"])["due_time"] == ""

    # كل الصفحات تشتغل بالإنجليزي وبدون نص عربي من الواجهة
    c.get("/lang/en")
    for url in ("/", "/subjects", "/tasks", "/schedule", "/focus", "/history", "/guide", "/contact", "/developers"):
        r = c.get(url)
        assert r.status_code == 200, url
        assert 'dir="ltr"' in r.get_data(as_text=True)
    assert "Weekly schedule" in c.get("/schedule").get_data(as_text=True)
    assert "4:30 PM" in c.get("/schedule").get_data(as_text=True)
    answer_en = c.get("/assistant/ask?q=What do I have today?").get_json()["html"]
    assert "You have" in answer_en and "today" in answer_en
    c.get("/lang/ar")

    with c.session_transaction() as sess:
        sess["csrf"] = "t"
    r = c.post(f"/tasks/{tasks[0]['id']}/toggle", headers={"X-Requested-With": "fetch", "X-CSRF-Token": "t"})
    data = r.get_json()
    assert {k: data[k] for k in ("ok", "done", "repeated")} == {"ok": True, "done": True, "repeated": False}
    assert "✅ أول خطوة" in data["badges"]          # أول شارة (وممكن معها 🌅 أو 🦉 حسب الساعة)
    assert store.get("tasks", tasks[0]["id"])["done_at"] != ""

    for page in ["/", "/subjects", "/subjects?group=عمل&sort=progress", "/tasks", "/history", "/history?tab=done",
                 "/guide", "/developers", "/contact"]:
        assert c.get(page).status_code == 200, page
    assert "<h3>تقرير الشغل</h3>" in c.get("/subjects?group=عمل").get_data(as_text=True)
    assert "<h3>الرياضيات</h3>" not in c.get("/subjects?group=عمل").get_data(as_text=True)

    # مستخدم ثاني ما يقدر يعدّل مهام الأول
    c2 = client_with_csrf()
    signup(c2, "other")
    assert post(c2, f"/tasks/{tasks[0]['id']}/delete").status_code == 404
    assert post(c2, f"/tasks/{tasks[0]['id']}/toggle").status_code == 404   # ولا يبدّل حالتها
    math = store.all("subjects", user_id=user["id"], name="الرياضيات")[0]
    assert post(c2, f"/subjects/{math['id']}/group", group="x").status_code == 404
    assert post(c2, f"/subjects/{math['id']}/delete").status_code == 404
    assert post(c, "/subjects/99999/delete").status_code == 404         # تصنيف مو موجود
    assert c.get("/صفحة-مو-موجودة").status_code == 404

    # الصفحة السرية: الرابط + حساب المشرف
    token_url = "/admin/test-admin-token-1234567890"
    assert c.get("/admin").status_code == 404                       # بدون رابط
    assert c.get("/admin/wrong-token-1234567890").status_code == 404
    page = c.get(token_url)                                         # الرابط وحده يعرض نموذج دخول فقط
    assert page.status_code == 200 and "دخول المشرف" in page.get_data(as_text=True)
    assert "نشطون هذا الأسبوع" not in page.get_data(as_text=True)    # بيانات اللوحة ما تظهر
    assert c.get("/admin").status_code == 404                       # الرابط وحده ما يكفي
    assert c.get(token_url + "/logs.csv").status_code == 200 and b"id" not in c.get(token_url + "/logs.csv").data[:10]
    assert post(c, token_url, username="admin", password="wrong").status_code == 401
    assert post(c, token_url, username="tester", password="secret1").status_code == 401  # حساب عادي ما يدخل
    assert post(c, "/admin/wrong-token-1234567890", username="admin", password="admin-pass-123").status_code == 404
    assert c.get("/admin").status_code == 404
    assert post(c, token_url, username="admin", password="admin-pass-123").status_code == 302
    page = c.get("/admin")
    assert page.status_code == 200 and "نشطون هذا الأسبوع" in page.get_data(as_text=True)
    assert c.get("/admin/logs.csv").status_code == 200
    assert "لوحة المشرف" in c.get("/").get_data(as_text=True)       # رابط في القائمة
    assert client_with_csrf().get("/admin").status_code == 404      # متصفح ثاني ما يدخل
    post(c, "/logout")
    post(c, "/login", username="tester", password="secret1")
    assert c.get("/admin").status_code == 404                       # الخروج يلغي صلاحية المشرف
    post(c, "/logout")
    c.get(token_url)
    post(c, token_url, username="admin", password="admin-pass-123")
    post(c, "/login", username="tester", password="secret1")
    assert c.get("/admin").status_code == 200                       # الدخول ما يلغيها

    post(c, "/contact", body="اقتراح: وضع ليلي")
    assert len(store.all("messages")) == 1
    r = post(c, "/contact", body="رسالة ثانية", email="غلط")             # بريد غلط: ترجع الصفحة بخطأ
    assert r.status_code == 200 and len(store.all("messages")) == 1
    post(c, "/contact", body="رسالة ثانية", email="me@mail.com")
    saved = store.all("messages")[-1]
    assert saved["email"] == "me@mail.com" and saved["emailed"] is False  # الإيميل مو مضبوط في الاختبار
    assert saved["email_error"] == "not_configured"
    post(c, "/logout")
    assert 'id="scene"' in c.get("/").get_data(as_text=True)


def test_new_helpers():
    # التكرار
    assert studyflow.clean_repeat("weekly") == "weekly" and studyflow.clean_repeat("daily") == "daily"
    assert studyflow.clean_repeat("") == "" and studyflow.clean_repeat("yearly") == ""   # خاطئ: نوع مو موجود
    assert studyflow.next_due("2026-12-15", "weekly") == "2026-12-22"
    assert studyflow.next_due("2026-12-31", "daily") == "2027-01-01"                   # حدّي: آخر يوم في السنة
    assert studyflow.next_due("", "daily") == "" and studyflow.next_due("2026-12-15", "") == ""
    assert studyflow.next_due("غلط", "weekly") == ""
    # حقول نموذج المهمة
    form = {"title": "  مراجعة   الفصل ", "subject": "رياضيات", "due_date": "2026-12-20", "due_time": "09:00",
            "duration": "45", "priority": "high", "repeat": "weekly"}
    fields, error = studyflow.task_fields(form, {"رياضيات"})
    assert error is None and fields["title"] == "مراجعة الفصل" and fields["repeat"] == "weekly" and fields["duration"] == 45
    fields, error = studyflow.task_fields({**form, "due_date": ""}, {"رياضيات"})
    assert fields["due_time"] == "" and fields["repeat"] == "" and fields["duration"] == 0   # حدّي: بدون تاريخ
    assert studyflow.task_fields({**form, "subject": "مو موجود"}, {"رياضيات"})[0] is None
    assert studyflow.task_fields({**form, "title": "   "}, {"رياضيات"})[1] is not None
    # المهام اللي موعدها قرب (التنبيهات)
    now = datetime(2026, 12, 15, 14, 0)
    tasks = [{"id": 1, "title": "بعد 10", "done": False, "due_date": "2026-12-15", "due_time": "14:10"},
             {"id": 2, "title": "بعد 15 بالضبط", "done": False, "due_date": "2026-12-15", "due_time": "14:15"},
             {"id": 3, "title": "بعد 16", "done": False, "due_date": "2026-12-15", "due_time": "14:16"},
             {"id": 4, "title": "فات", "done": False, "due_date": "2026-12-15", "due_time": "13:59"},
             {"id": 5, "title": "منجزة", "done": True, "due_date": "2026-12-15", "due_time": "14:05"},
             {"id": 6, "title": "بكرة", "done": False, "due_date": "2026-12-16", "due_time": "14:05"},
             {"id": 7, "title": "بدون وقت", "done": False, "due_date": "2026-12-15", "due_time": ""}]
    assert [t["id"] for t in studyflow.due_soon(tasks, now)] == [1, 2]
    assert studyflow.due_soon([], now) == []
    with studyflow.app.test_request_context("/", headers={"CF-Connecting-IP": "1.2.3.4"}):
        assert studyflow.client_ip() == "1.2.3.4"
    with studyflow.app.test_request_context("/", headers={"X-Forwarded-For": "5.6.7.8, 10.0.0.1"}):
        assert studyflow.client_ip() == "5.6.7.8"


def test_new_features():
    store = studyflow.store()
    c = client_with_csrf()
    signup(c, "newbie")
    user = store.all("users", username="newbie")[0]
    post(c, "/subjects/add", name="علوم", group="دراسة", color="#3B5BDB")
    post(c, "/subjects/add", name="فن", group="شخصي")

    # تعديل مهمة
    post(c, "/tasks/add", title="تجربة", subject="علوم", priority="low")
    task = store.all("tasks", user_id=user["id"], title="تجربة")[0]
    page = c.get(f"/tasks/{task['id']}/edit").get_data(as_text=True)
    assert "تعديل المهمة" in page and 'value="تجربة"' in page
    r = post(c, f"/tasks/{task['id']}/edit", title="تجربة معدّلة", subject="فن", due_date="2026-12-20",
             due_time="10:00", duration="30", priority="high", next="/tasks")
    assert r.status_code == 302
    task = store.get("tasks", task["id"])
    assert (task["title"], task["subject"], task["due_time"], task["priority"]) == ("تجربة معدّلة", "فن", "10:00", "high")
    assert post(c, f"/tasks/{task['id']}/edit", title="", subject="فن").status_code == 400     # خاطئ: عنوان فاضي
    assert post(c, f"/tasks/{task['id']}/edit", title="x", subject="مو موجود").status_code == 400
    other = client_with_csrf()
    signup(other, "other2")
    assert other.get(f"/tasks/{task['id']}/edit").status_code == 404                       # مهمة غيره

    # تعديل تصنيف: الاسم الجديد ينتقل لمهامه
    science = store.all("subjects", user_id=user["id"], name="فن")[0]
    post(c, f"/subjects/{science['id']}/edit", name="رسم", group="هوايات", color="#C2255C")
    science = store.get("subjects", science["id"])
    assert (science["name"], science["group"], science["color"]) == ("رسم", "هوايات", "#C2255C")
    assert store.get("tasks", task["id"])["subject"] == "رسم"
    post(c, f"/subjects/{science['id']}/edit", name="علوم")                                  # خاطئ: اسم مكرر
    assert store.get("subjects", science["id"])["name"] == "رسم"
    assert post(other, f"/subjects/{science['id']}/edit", name="x").status_code == 404

    # مهمة متكررة: لما تنجز تنضاف المرة الجاية
    post(c, "/tasks/add", title="تمرين", subject="علوم", due_date="2026-12-15", repeat="weekly")
    weekly = store.all("tasks", user_id=user["id"], title="تمرين")[0]
    with c.session_transaction() as sess:
        sess["csrf"] = "t"
    r = c.post(f"/tasks/{weekly['id']}/toggle", headers={"X-Requested-With": "fetch", "X-CSRF-Token": "t"})
    assert r.get_json()["repeated"] is True
    copies = store.all("tasks", user_id=user["id"], title="تمرين")
    assert sorted(t["due_date"] for t in copies) == ["2026-12-15", "2026-12-22"]
    assert store.get("tasks", weekly["id"])["repeat"] == ""                                # القديمة ما تتكرر مرة ثانية
    post(c, f"/tasks/{weekly['id']}/toggle")
    post(c, f"/tasks/{weekly['id']}/toggle")
    assert len(store.all("tasks", user_id=user["id"], title="تمرين")) == 2

    # تصدير CSV والتنبيهات والوضع الداكن
    csv_text = c.get("/tasks/export.csv").get_data(as_text=True)
    assert csv_text.startswith("\ufeff") and "تجربة معدّلة" in csv_text and "تمرين" in csv_text
    assert other.get("/tasks/export.csv").get_data(as_text=True).count("\n") == 1          # غيره: العناوين بس
    assert c.get("/reminders").get_json()["ok"] is True
    r = c.get("/theme/dark?next=/tasks")
    assert r.status_code == 302 and "theme=dark" in r.headers["Set-Cookie"]
    assert 'data-theme="dark"' in c.get("/tasks").get_data(as_text=True)
    visitor = client_with_csrf()
    landing = visitor.get("/").get_data(as_text=True)
    assert 'data-theme' not in landing.split(">")[0] and 'class="theme-icon"' in landing     # صفحة 3D تتبع الجهاز، وفيها زر
    visitor.get("/theme/dark?next=/")
    assert 'data-theme="dark"' in visitor.get("/").get_data(as_text=True)                   # وتصير داكنة لو اختارها
    assert "/theme/light" in visitor.get("/").get_data(as_text=True)                         # والزر يرجعها فاتحة
    c.get("/theme/auto")
    assert 'data-theme' not in c.get("/tasks").get_data(as_text=True).split(">")[0]
    assert c.get("/theme/purple").status_code == 404

    # الحساب: تغيير كلمة المرور
    assert c.get("/account").status_code == 200
    assert post(c, "/account", action="password", current="wrong1", password="newpass1", confirm="newpass1").status_code == 400
    assert post(c, "/account", action="password", current="secret1", password="secret1", confirm="secret1").status_code == 400
    assert post(c, "/account", action="password", current="secret1", password="new12", confirm="new12").status_code == 400
    assert post(c, "/account", action="password", current="secret1", password="newpass1", confirm="newpass1").status_code == 302
    post(c, "/logout")
    assert post(c, "/login", username="newbie", password="secret1").status_code == 200       # القديمة ما تشتغل
    assert post(c, "/login", username="newbie", password="newpass1").status_code == 302

    # الحساب: حذف الحساب
    post(c, "/account/delete", password="wrong", confirm="حذف")
    assert store.get("users", user["id"]) is not None
    post(c, "/account/delete", password="newpass1", confirm="لا")
    assert store.get("users", user["id"]) is not None
    post(c, "/account/delete", password="newpass1", confirm="حذف")
    assert store.get("users", user["id"]) is None
    for table in ("subjects", "tasks", "focus", "logs"):
        assert store.all(table, user_id=user["id"]) == []
    assert c.get("/tasks").status_code == 302                                              # طلع من الحساب

    # على Vercel: يحوّل للموقع الرسمي على Cloudflare
    os.environ["VERCEL"] = "1"
    try:
        r = c.get("/tasks?x=1")
        assert r.status_code == 301 and r.headers["Location"] == studyflow.SITE_URL + "/tasks?x=1"
        os.environ["KEEP_VERCEL"] = "1"
        assert c.get("/guide").status_code == 200
    finally:
        os.environ.pop("VERCEL", None)
        os.environ.pop("KEEP_VERCEL", None)


def code_from(mail):
    """يطلع رمز الـ 6 أرقام من نص الإيميل."""
    return re.search(r"\b(\d{6})\b", mail[2]).group(1)


def test_email_features():
    store = studyflow.store()
    for a in store.all("attempts"):
        store.delete("attempts", id=a["id"])
    with mailbox() as sent:
        # التسجيل يحتاج إيميل صحيح وغير مكرر
        c = client_with_csrf()
        r = post(c, "/register", username="mailer1", email="", password="secret1", confirm="secret1")
        assert r.status_code == 200 and "اكتب إيميلك" in r.get_data(as_text=True)
        r = post(c, "/register", username="mailer1", email="not-an-email", password="secret1", confirm="secret1")
        assert "الإيميل غير صحيح" in r.get_data(as_text=True) and store.all("users", username="mailer1") == []
        r = post(c, "/register", username="mailer1", email="Mailer1@Example.com", password="secret1", confirm="secret1")
        assert r.status_code == 302 and r.headers["Location"].endswith("/verify")
        user = store.all("users", username="mailer1")[0]
        assert user["email"] == "mailer1@example.com" and not user["email_verified"]
        assert len(sent) == 1 and sent[0][0] == "mailer1@example.com" and "رمز التحقق" in sent[0][1]
        code = code_from(sent[0])
        assert store.all("codes", user_id=user["id"])[0]["code_hash"] != code     # نحفظ البصمة مو الرمز
        dup = client_with_csrf()
        r = post(dup, "/register", username="mailer2", email="MAILER1@example.com", password="secret1", confirm="secret1")
        assert "مسجّل بحساب ثاني" in r.get_data(as_text=True)                       # نفس الإيميل بحروف كبيرة

        # قبل التأكيد: كل الصفحات تحوّل لصفحة الرمز
        assert c.get("/tasks").headers["Location"].endswith("/verify")
        assert "أرسلنا رمز من 6 أرقام" in c.get("/verify").get_data(as_text=True)
        assert post(c, "/verify", action="resend").status_code == 302 and len(sent) == 1   # قبل دقيقة: ما نرسل
        wrong = "000000" if code != "000000" else "111111"
        post(c, "/verify", action="code", code=wrong)
        assert not store.get("users", user["id"])["email_verified"]
        assert store.all("codes", user_id=user["id"])[0]["tries"] == 1
        r = post(c, "/verify", action="code", code=code[:3] + " " + code[3:])        # المسافة مقبولة
        assert r.status_code == 302 and store.get("users", user["id"])["email_verified"]
        assert store.all("codes", user_id=user["id"]) == []                         # الرمز ينمسح بعد الاستخدام
        assert c.get("/tasks").status_code == 200
        assert c.get("/verify").headers["Location"].endswith("/")                  # مؤكّد: يرجع للرئيسية

        # الرمز ينقفل بعد 5 محاولات غلط، وينتهي بعد 15 دقيقة
        with studyflow.app.test_request_context("/"):
            studyflow.store().add("codes", {"user_id": 999, "purpose": "verify", "tries": 5, "created_at": studyflow.now_iso(),
                                            "code_hash": studyflow.code_hash(999, "verify", "123456")})
            assert not studyflow.check_verify_code({"id": 999}, "123456")
            store.delete("codes", user_id=999)
            old = (datetime.now(timezone.utc) - timedelta(minutes=studyflow.CODE_MINUTES + 1)).isoformat(timespec="seconds")
            studyflow.store().add("codes", {"user_id": 999, "purpose": "verify", "tries": 0, "created_at": old,
                                            "code_hash": studyflow.code_hash(999, "verify", "123456")})
            assert not studyflow.check_verify_code({"id": 999}, "123456")
            store.delete("codes", user_id=999)
            assert not studyflow.check_verify_code({"id": 999}, "")

        # حساب قديم بدون إيميل: يضيفه من صفحة التأكيد
        legacy = store.add("users", {"username": "oldie", "password_hash": passwords.hash_password("secret1"),
                                     "created_at": studyflow.now_iso(), "email": "", "email_verified": False})
        old_client = client_with_csrf()
        r = post(old_client, "/login", username="oldie", password="secret1")
        assert r.headers["Location"].endswith("/verify")
        assert "ما فيه إيميل" in old_client.get("/verify").get_data(as_text=True)
        post(old_client, "/verify", action="email", email="mailer1@example.com")    # مأخوذ
        assert store.get("users", legacy["id"])["email"] == ""
        before = len(sent)
        post(old_client, "/verify", action="email", email="oldie@example.com")
        assert store.get("users", legacy["id"])["email"] == "oldie@example.com" and len(sent) == before + 1
        post(old_client, "/verify", action="code", code=code_from(sent[-1]))
        assert store.get("users", legacy["id"])["email_verified"]

        # نسيت كلمة المرور: نفس الرد للكل، والرابط يشتغل مرة وحدة
        before = len(sent)
        anon = client_with_csrf()
        r = post(anon, "/forgot", who="nobody-here")
        assert r.status_code == 302 and len(sent) == before                          # ما نكشف إن الحساب مو موجود
        post(anon, "/forgot", who="MAILER1@example.com")
        assert len(sent) == before + 1 and "استرجاع" in sent[-1][1]
        link = re.search(r"http://localhost(/reset/\S+)", sent[-1][2]).group(1)
        assert "كلمة مرور جديدة" in anon.get(link).get_data(as_text=True)
        assert post(anon, link, password="new-pass1", confirm="other").status_code == 400
        r = post(anon, link, password="new-pass1", confirm="new-pass1")
        assert r.headers["Location"].endswith("/login")
        assert "تغيّرت كلمة المرور" in sent[-1][1]                                  # إيميل تنبيه بعد التغيير
        assert anon.get(link).headers["Location"].endswith("/forgot")              # الرابط ما يشتغل مرتين
        assert anon.get("/reset/fake-token").headers["Location"].endswith("/forgot")
        assert post(anon, "/login", username="mailer1", password="new-pass1").status_code == 302
        for _i in range(studyflow.MAX_ATTEMPTS):                                    # طلبات كثيرة تنقفل
            post(anon, "/forgot", who="x")
        assert post(anon, "/forgot", who="mailer1").status_code == 429
        for a in store.all("attempts"):
            store.delete("attempts", id=a["id"])

        # صفحة الحساب: تغيير الإيميل يرجّعه غير مؤكّد ويرسل رمز + تنبيه للإيميل القديم
        page = anon.get("/account").get_data(as_text=True)
        assert "mailer1@example.com" in page and "تنبيهات الإيميل" in page
        assert post(anon, "/account", action="email", email="new@example.com", current="wrong").status_code == 400
        assert post(anon, "/account", action="email", email="oldie@example.com", current="new-pass1").status_code == 400
        before = len(sent)
        post(anon, "/account", action="email", email="fresh@example.com", current="new-pass1")
        user = store.get("users", user["id"])
        assert user["email"] == "fresh@example.com" and not user["email_verified"]
        assert [m[0] for m in sent[before:]] == ["mailer1@example.com", "fresh@example.com"]
        post(anon, "/verify", action="code", code=code_from(sent[-1]))
        post(anon, "/account", action="notify", notify_reminders="1")                # نطفي ملخص الصبح
        user = store.get("users", user["id"])
        assert user["notify_reminders"] and not user["notify_summary"]
        before = len(sent)
        post(anon, "/account", action="password", current="new-pass1", password="new-pass2", confirm="new-pass2")
        assert len(sent) == before + 1 and sent[-1][0] == "fresh@example.com"

        # المهام المجدولة: تذكير مرة وحدة قبل المهمة، وملخص الصبح الساعة 7
        now = datetime(2026, 12, 16, 7, 0, tzinfo=studyflow.RIYADH)
        task = store.add("tasks", {"user_id": user["id"], "title": "مذاكرة", "subject": "علوم", "priority": "high",
                                   "due_date": "2026-12-16", "due_time": "07:10", "duration": 30, "done": False,
                                   "created_at": studyflow.now_iso()})
        store.update("users", user["id"], notify_summary=True, lang="en")
        before = len(sent)
        with studyflow.app.app_context():
            assert studyflow.run_scheduled_jobs(now) >= 2
            mine = [m for m in sent[before:] if m[0] == "fresh@example.com"]
            assert any("Reminder" in m[1] and "مذاكرة" in m[1] for m in mine)           # بلغة المستخدم
            assert any("Your day" in m[1] and "مذاكرة" in m[2] for m in mine)
            assert store.get("tasks", task["id"])["reminded"]
            assert store.get("users", user["id"])["summary_sent"] == "2026-12-16"
            before = len(sent)
            studyflow.run_scheduled_jobs(now + timedelta(minutes=5))                    # ما يتكرر
            assert [m for m in sent[before:] if m[0] == "fresh@example.com"] == []
        post(anon, "/subjects/add", name="علوم", group="دراسة")
        r = post(anon, f"/tasks/{task['id']}/edit", title="مذاكرة", subject="علوم", due_date="2026-12-16",
                 due_time="08:00", duration="30", priority="high")
        assert r.status_code == 302 and not store.get("tasks", task["id"])["reminded"]   # تعديل الوقت = تذكير جديد

        # بدون إعدادات الإيميل: الإرسال يفشل بهدوء
        with studyflow.app.test_request_context("/"):
            saved = os.environ.pop("MAIL_USERNAME")
            assert studyflow.send_verify_code({"id": 998, "username": "x", "lang": "ar"}, "x@example.com") == "failed"
            os.environ["MAIL_USERNAME"] = saved
            store.delete("codes", user_id=998)

    # language(): يبدل لغة _() مؤقتًا ويرجعها
    with studyflow.app.app_context():
        with studyflow.language("en"):
            assert i18n._("الإيميل") == "Email"
        with studyflow.language("xx"):
            assert i18n._("الإيميل") == "الإيميل"
        assert i18n._("الإيميل") == "الإيميل"


def test_more_features():
    store = studyflow.store()
    for a in store.all("attempts"):
        store.delete("attempts", id=a["id"])

    # التقرير الأسبوعي: حالة عادية + أسبوع فاضي
    today = date(2026, 12, 18)                                       # جمعة
    tasks = [
        {"done": True, "done_at": "2026-12-17T08:00:00+00:00", "due_date": "", "title": "a"},
        {"done": True, "done_at": "2026-12-17T09:00:00+00:00", "due_date": "", "title": "b"},
        {"done": True, "done_at": "2026-12-15T09:00:00+00:00", "due_date": "", "title": "c"},
        {"done": True, "done_at": "2026-12-05T09:00:00+00:00", "due_date": "", "title": "old"},   # الأسبوع اللي قبله
        {"done": False, "done_at": "", "due_date": "2026-12-01", "title": "late"},
        {"done": False, "done_at": "", "due_date": "2026-12-30", "title": "later"},
    ]
    focus = [{"minutes": 25, "created_at": "2026-12-16T10:00:00+00:00"}, {"minutes": 50, "created_at": "2026-11-01T10:00:00+00:00"}]
    report = studyflow.weekly_report(tasks, focus, today)
    assert (report["done"], report["focus_minutes"], report["sessions"]) == (3, 25, 1)
    assert report["best_day"] == date(2026, 12, 17) and report["best_count"] == 2
    assert (report["pending"], report["overdue"], report["prev_done"]) == (2, 1, 1)
    empty = studyflow.weekly_report([], [], today)
    assert empty["done"] == 0 and empty["best_day"] is None
    with studyflow.app.test_request_context("/"):
        lines = studyflow.weekly_lines({"username": "x"}, report)
        assert any("أنجزت 3" in line for line in lines) and any("أحسن" in line for line in lines)
        assert not any("أفضل يوم" in line for line in studyflow.weekly_lines({"username": "x"}, empty))

    with mailbox() as sent:
        c = client_with_csrf()
        signup(c, "weekly1")
        user = store.all("users", username="weekly1")[0]
        assert user["notify_weekly"]
        with studyflow.app.app_context():
            friday9 = datetime(2026, 12, 18, 9, 0, tzinfo=studyflow.RIYADH)
            studyflow.run_scheduled_jobs(friday9)
            assert any(m[0] == "weekly1@example.com" and "الأسبوعي" in m[1] for m in sent)
            before = len(sent)
            studyflow.run_scheduled_jobs(friday9 + timedelta(minutes=5))           # مرة وحدة بس
            studyflow.run_scheduled_jobs(datetime(2026, 12, 17, 9, 0, tzinfo=studyflow.RIYADH))  # خميس: لا
            assert not any(m[0] == "weekly1@example.com" for m in sent[before:])
        post(c, "/account", action="notify", notify_reminders="1", notify_summary="1")
        assert not store.get("users", user["id"])["notify_weekly"]

    # مجموعات الدراسة
    a, b, outsider = client_with_csrf(), client_with_csrf(), client_with_csrf()
    signup(a, "leader1")
    signup(b, "member1")
    signup(outsider, "outsider1")
    assert "مجموعاتي" in a.get("/groups").get_data(as_text=True)
    assert post(a, "/groups/new", name="   ").status_code == 302 and store.all("groups", owner_id=store.all("users", username="leader1")[0]["id"]) == []
    r = post(a, "/groups/new", name="  شلة   الفيزياء ")
    group = store.all("groups", name="شلة الفيزياء")[0]                      # المسافات انشالت
    assert r.headers["Location"].endswith(f"/groups/{group['id']}")
    assert len(group["code"]) == 6 and all(ch in studyflow.CODE_CHARS for ch in group["code"])
    assert outsider.get(f"/groups/{group['id']}").status_code == 404           # مو عضو
    post(b, "/groups/join", code=group["code"].lower())                       # الحروف الصغيرة تمشي
    assert len(store.all("members", group_id=group["id"])) == 2
    post(b, "/groups/join", code=group["code"])                               # مرتين: ما يتكرر
    assert len(store.all("members", group_id=group["id"])) == 2
    post(b, f"/groups/{group['id']}/tasks", title="حل التمارين", due_date="2026-12-20")
    post(b, f"/groups/{group['id']}/tasks", title="   ")                        # فاضي: ما ينضاف
    items = store.all("group_tasks", group_id=group["id"])
    assert len(items) == 1
    post(a, f"/groups/{group['id']}/tasks/{items[0]['id']}/toggle")
    assert store.get("group_tasks", items[0]["id"])["done_by"] == "leader1"
    page = b.get(f"/groups/{group['id']}").get_data(as_text=True)
    assert "حل التمارين" in page and "leader1" in page and "member1" in page
    assert post(outsider, f"/groups/{group['id']}/tasks", title="x").status_code == 404
    post(a, f"/groups/{group['id']}/tasks", title="مهمة القائد")
    leader_task = store.all("group_tasks", title="مهمة القائد")[0]
    assert post(b, f"/groups/{group['id']}/tasks/{leader_task['id']}/delete").status_code == 403   # مو حقه
    assert post(b, f"/groups/{group['id']}/code").status_code == 403
    old_code = group["code"]
    post(a, f"/groups/{group['id']}/code")
    assert store.get("groups", group["id"])["code"] != old_code
    # تخمين الرموز ينقفل
    for _i in range(studyflow.MAX_ATTEMPTS):
        post(outsider, "/groups/join", code="ZZZZZZ")
    post(outsider, "/groups/join", code=store.get("groups", group["id"])["code"])
    assert len(store.all("members", group_id=group["id"])) == 2
    for x in store.all("attempts"):
        store.delete("attempts", id=x["id"])
    # الترتيب
    member = store.all("users", username="member1")[0]
    store.add("tasks", {"user_id": member["id"], "title": "خاص", "subject": "s", "done": True, "done_at": studyflow.now_iso()})
    with studyflow.app.test_request_context("/"):
        from flask import g
        g.user = member
        board = studyflow.group_board(store.get("groups", group["id"]), studyflow.local_today())
        assert [row["name"] for row in board] == ["member1", "leader1"] and board[0]["me"] and board[1]["owner"]
    assert "خاص" not in a.get(f"/groups/{group['id']}").get_data(as_text=True)   # مهامه الخاصة ما تبان
    post(b, f"/groups/{group['id']}/leave")
    assert len(store.all("members", group_id=group["id"])) == 1
    post(a, f"/groups/{group['id']}/leave")                                   # صاحبها طلع: تنحذف
    assert store.get("groups", group["id"]) is None and store.all("group_tasks", group_id=group["id"]) == []

    # إيقاف وحذف من المشرف
    admin = client_with_csrf()
    assert post(admin, f"/admin/users/{member['id']}/disable").status_code == 404   # بدون دخول المشرف
    with admin.session_transaction() as sess:
        sess["admin_ok"] = True
    assert "إدارة المستخدمين" in admin.get("/admin").get_data(as_text=True)
    assert "كل المستخدمين" in admin.get("/admin/users").get_data(as_text=True)
    post(admin, f"/admin/users/{member['id']}/disable")
    assert store.get("users", member["id"])["disabled"]
    assert b.get("/tasks").status_code == 302                                 # انطرد من الجلسة
    r = post(b, "/login", username="member1", password="secret1")
    assert r.status_code == 403 and "موقوف" in r.get_data(as_text=True)
    post(admin, f"/admin/users/{member['id']}/enable")
    assert post(b, "/login", username="member1", password="secret1").status_code == 302
    assert post(admin, f"/admin/users/{member['id']}/explode").status_code == 404
    post(admin, f"/admin/users/{member['id']}/delete", confirm="wrong")
    assert store.get("users", member["id"]) is not None
    post(admin, f"/admin/users/{member['id']}/delete", confirm="member1")
    assert store.get("users", member["id"]) is None and store.all("tasks", user_id=member["id"]) == []

    # حساب مشرف عادي: يدخل من صفحة الدخول وتفتح له لوحة المشرف بدون الرابط السري
    boss = client_with_csrf()
    signup(boss, "boss1")
    boss_user = store.all("users", username="boss1")[0]
    assert boss.get("/admin").status_code == 404                              # قبل: مستخدم عادي
    store.update("users", boss_user["id"], is_admin=True)
    assert boss.get("/admin").status_code == 200 and "لوحة المشرف" in boss.get("/").get_data(as_text=True)
    victim = store.all("users", username="leader1")[0]
    post(boss, f"/admin/users/{victim['id']}/disable")
    assert store.get("users", victim["id"])["disabled"]
    post(boss, f"/admin/users/{victim['id']}/enable")
    post(admin, f"/admin/users/{boss_user['id']}/disable")                    # المشرف ما ينوقف
    post(admin, f"/admin/users/{boss_user['id']}/delete", confirm="boss1")
    assert not store.get("users", boss_user["id"])["disabled"] and store.get("users", boss_user["id"])

    # إدارة المستخدمين
    assert boss.get("/admin/users").status_code == 200
    assert client_with_csrf().get("/admin/users").status_code == 404           # مو مشرف
    r = post(boss, "/admin/users", action="one", username="made1", email="Made1@Example.com", is_admin="")
    page = r.get_data(as_text=True)
    temp = re.search(r'<code dir="ltr">([A-Z0-9]{4}-[A-Z0-9]{4})</code>', page).group(1)
    made = store.all("users", username="made1")[0]
    assert made["email"] == "made1@example.com" and made["email_verified"] and made["must_change"] and not made["is_admin"]
    assert post(boss, "/admin/users", action="one", username="made1").status_code == 400   # مكرر
    assert post(boss, "/admin/users", action="one", username="x").status_code == 400       # قصير
    # يدخل بالكلمة المؤقتة ولازم يغيرها قبل أي صفحة
    newcomer = client_with_csrf()
    assert post(newcomer, "/login", username="made1", password=temp).status_code == 302
    r = newcomer.get("/tasks")
    assert r.headers["Location"].endswith("/account")
    post(newcomer, "/account", action="password", current=temp, password="mine123", confirm="mine123")
    assert not store.get("users", made["id"])["must_change"] and newcomer.get("/tasks").status_code == 200
    # كثير مرة وحدة: الصحيح ينشأ والغلط يطلع سببه
    r = post(boss, "/admin/users", action="bulk", lines="bulk_a\nbulk_b,b@example.com\nx\nmade1\n\n")
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and page.count('<code dir="ltr">') == 2 and "مأخوذ" in page
    nomail = store.all("users", username="bulk_a")[0]
    assert nomail["email"] == "" and not nomail["email_verified"]                # يضيف إيميله أول ما يدخل
    assert post(boss, "/admin/users", action="bulk", lines="\n".join(f"u{i:03d}" for i in range(51))).status_code == 400
    assert "bulk_b" in boss.get("/admin/users?q=BULK").get_data(as_text=True)
    assert "made1" not in boss.get("/admin/users?q=bulk").get_data(as_text=True)
    # كلمة مرور مؤقتة + تأكيد إيميل + صلاحية مشرف
    r = post(boss, f"/admin/users/{made['id']}/reset", next="/admin/users")
    assert r.headers["Location"].endswith("/admin/users") and store.get("users", made["id"])["must_change"]
    post(boss, f"/admin/users/{nomail['id']}/verify")                          # بدون إيميل: ما يصير
    assert not store.get("users", nomail["id"])["email_verified"]
    post(boss, f"/admin/users/{made['id']}/make_admin")
    assert store.get("users", made["id"])["is_admin"]
    post(boss, f"/admin/users/{made['id']}/delete", confirm="made1")            # مشرف: لازم تسحب الصلاحية أول
    assert store.get("users", made["id"]) is not None
    post(boss, f"/admin/users/{made['id']}/remove_admin")
    post(boss, f"/admin/users/{made['id']}/delete", confirm="made1")
    assert store.get("users", made["id"]) is None
    post(boss, f"/admin/users/{boss_user['id']}/remove_admin")                 # ما يشيل الصلاحية من نفسه
    assert store.get("users", boss_user["id"])["is_admin"]
    assert post(boss, f"/admin/users/{nomail['id']}/hack").status_code == 404
    assert post(boss, f"/admin/users/{nomail['id']}/reset", next="https://evil.com").headers["Location"].endswith("/admin/users")
    post(boss, "/logout")
    assert boss.get("/admin").status_code == 404                              # بعد الخروج: ما فيه لوحة

    # صور الفريق: من المجلد على الجهاز، ومن قائمة الملفات على Cloudflare
    assert studyflow.team_photo("ayed") == "img/team/ayed.jpg"
    assert studyflow.team_photo("nobody") is None
    studyflow.app.config["STATIC_FILES"] = {"img/team/rawaf.png"}
    try:
        assert studyflow.team_photo("rawaf") == "img/team/rawaf.png" and studyflow.team_photo("ayed") is None
    finally:
        del studyflow.app.config["STATIC_FILES"]
    assert 'src="/static/img/team/mohammed.jpg"' in client_with_csrf().get("/developers").get_data(as_text=True)

    # التطبيق (PWA)
    c = client_with_csrf()
    manifest = c.get("/manifest.webmanifest")
    data = manifest.get_json(force=True)
    assert manifest.status_code == 200 and data["start_url"] and {i["sizes"] for i in data["icons"]} == {"192x192", "512x512"}
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and sw.headers["Service-Worker-Allowed"] == "/" and b"caches" in sw.data
    sw.close()
    assert "بدون إنترنت" in c.get("/offline").get_data(as_text=True)
    assert 'rel="manifest"' in c.get("/guide").get_data(as_text=True)
    for icon in data["icons"]:                                                 # الأيقونات موجودة فعلًا
        assert os.path.exists(icon["src"].lstrip("/")), icon["src"]


@contextlib.contextmanager
def push_box(status=201):
    """يشغّل تنبيهات الجوال بمفتاح تجربة، ويلتقط طلبات الـ push بدل ما ترسل: (الرابط، الهيدرز)."""
    calls, original = [], push.POST
    saved = os.environ.get("VAPID_PRIVATE")
    os.environ["VAPID_PRIVATE"] = push.generate_private_key()
    push.POST = lambda url, headers: calls.append((url, headers)) or status
    try:
        yield calls
    finally:
        push.POST = original
        os.environ.pop("VAPID_PRIVATE", None)
        if saved is not None:
            os.environ["VAPID_PRIVATE"] = saved


def test_calendar_push_badges():
    store = studyflow.store()
    for a in store.all("attempts"):
        store.delete("attempts", id=a["id"])

    # ---- السلاسل ----
    d = date(2026, 12, 10)
    assert studyflow.longest_streak(set()) == 0                                       # حدّي: فاضي
    assert studyflow.longest_streak({d}) == 1
    days = {d, d + timedelta(1), d + timedelta(2), d + timedelta(5), d + timedelta(6)}
    assert studyflow.longest_streak(days) == 3                                        # أطول وحدة مو آخر وحدة

    # ---- ملف التقويم ----
    assert studyflow.ics_escape("a,b;c\\d\nس") == "a\\,b\\;c\\\\d\\nس"
    long_line = "SUMMARY:" + "مراجعة " * 30
    folded = studyflow.ics_fold(long_line)
    assert all(len(part.encode("utf-8")) <= 75 for part in folded.split("\r\n"))     # كل سطر ≤ 75 بايت
    assert folded.replace("\r\n ", "") == long_line                                  # يرجع نفسه بعد الدمج
    assert studyflow.ics_fold("SHORT") == "SHORT"
    now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    items = [
        {"id": 1, "title": "اختبار, فيزياء", "subject": "علوم", "due_date": "2026-12-20", "due_time": "16:30", "duration": 90, "done": False},
        {"id": 2, "title": "تسليم", "subject": "", "due_date": "2026-12-21", "due_time": "", "duration": 0, "done": True},
        {"id": 3, "title": "بدون تاريخ", "subject": "", "due_date": "", "due_time": "", "duration": 0, "done": False},
    ]
    ics = studyflow.build_calendar(items, [{"id": 9, "title": "مذاكرة جماعية", "due_date": "2026-12-22", "done": False,
                                            "group_name": "شلة"}], now)
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert "DTSTART:20261220T133000Z" in ics and "DTEND:20261220T150000Z" in ics       # الرياض 4:30 = 13:30 UTC
    assert "SUMMARY:اختبار\\, فيزياء" in ics and "TRIGGER:-PT15M" in ics
    assert "DTSTART;VALUE=DATE:20261221" in ics and "SUMMARY:✓ تسليم" in ics          # يوم كامل + منجزة
    assert ics.count("BEGIN:VALARM") == 1                                             # المنجزة ما لها تنبيه
    assert "بدون تاريخ" not in ics and "SUMMARY:👥 مذاكرة جماعية" in ics
    assert ics.count("BEGIN:VEVENT") == 3

    c, other = client_with_csrf(), client_with_csrf()
    assert c.get("/calendar.ics").status_code == 302                                  # يحتاج دخول
    signup(c, "calendar1")
    signup(other, "calendar2")
    user = store.all("users", username="calendar1")[0]
    post(c, "/subjects/add", name="علوم")
    post(c, "/tasks/add", title="درس", subject="علوم", due_date="2026-12-20", due_time="09:00", priority="high")
    r = c.get("/calendar.ics")
    assert r.status_code == 200 and r.mimetype == "text/calendar" and "attachment" in r.headers["Content-Disposition"]
    assert "SUMMARY:درس" in r.get_data(as_text=True)
    assert "جهّز رابط التقويم" in c.get("/schedule").get_data(as_text=True)
    post(c, "/calendar/link")
    token = store.get("users", user["id"])["cal_token"]
    assert len(token) >= 20 and token in c.get("/schedule").get_data(as_text=True)
    anon = studyflow.app.test_client()
    feed = anon.get(f"/calendar/{token}.ics")                                         # بدون دخول: الرابط يكفي
    assert feed.status_code == 200 and "SUMMARY:درس" in feed.get_data(as_text=True)
    assert "درس" not in other.get("/calendar.ics").get_data(as_text=True)              # كل واحد تقويمه
    assert anon.get("/calendar/short.ics").status_code == 404
    assert anon.get("/calendar/" + "x" * 32 + ".ics").status_code == 404
    post(c, "/calendar/link")                                                         # رابط جديد: القديم يوقف
    assert anon.get(f"/calendar/{token}.ics").status_code == 404
    token = store.get("users", user["id"])["cal_token"]
    store.update("users", user["id"], disabled=True)
    assert anon.get(f"/calendar/{token}.ics").status_code == 404                      # الحساب الموقوف
    store.update("users", user["id"], disabled=False)

    # ---- تنبيهات الجوال ----
    assert push.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert push.allowed_endpoint("https://web.push.apple.com/QGxx")
    assert not push.allowed_endpoint("http://fcm.googleapis.com/x")                   # لازم https
    assert not push.allowed_endpoint("https://evil.com/fcm.googleapis.com")           # خدمة غير معروفة
    assert not push.allowed_endpoint("https://fcm.googleapis.com.evil.com/x")
    assert not push.allowed_endpoint("")
    key = push.generate_private_key()
    point = push.unb64url(push.public_key(key))
    assert len(point) == 65 and point[0] == 4
    assert push.on_curve((int.from_bytes(point[1:33], "big"), int.from_bytes(point[33:], "big")))
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        token_jwt = push.vapid_token("https://fcm.googleapis.com/fcm/send/x", key, "https://site", now=1000)
        head, body, sig = token_jwt.split(".")
        raw = push.unb64url(sig)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point).verify(
            encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
            f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))                    # التوقيع صحيح (يرفع خطأ لو غلط)
        assert json.loads(push.unb64url(body)) == {"aud": "https://fcm.googleapis.com", "exp": 1000 + 12 * 3600, "sub": "https://site"}
    except ImportError:
        pass
    try:
        push.public_key(push.b64url(b"\x00" * 32))                                    # خاطئ: صفر
        assert False
    except ValueError:
        pass
    assert push.send("https://fcm.googleapis.com/fcm/send/x", "s") == 0               # بدون مفتاح: ما يرسل

    endpoint = "https://fcm.googleapis.com/fcm/send/device-1"
    json_post = lambda client, url, data: client.post(url, json=data, headers={"X-CSRF-Token": "t"})   # noqa: E731
    with c.session_transaction() as sess:
        sess["csrf"] = "t"
    assert json_post(c, "/push/subscribe", {"endpoint": "https://evil.com/x"}).status_code == 400
    assert json_post(c, "/push/subscribe", {"endpoint": endpoint}).get_json() == {"ok": True}
    json_post(c, "/push/subscribe", {"endpoint": endpoint})                           # نفس الجهاز ما يتكرر
    assert len(store.all("push_subs", user_id=user["id"])) == 1
    for i in range(12):
        json_post(c, "/push/subscribe", {"endpoint": f"{endpoint}-{i}"})
    assert len(store.all("push_subs", user_id=user["id"])) == 10                      # أقصى 10 أجهزة
    for sub in store.all("push_subs", user_id=user["id"]):
        store.delete("push_subs", id=sub["id"])
    json_post(c, "/push/subscribe", {"endpoint": endpoint})
    with push_box() as calls:
        assert "تنبيهات على الجوال" in c.get("/account").get_data(as_text=True)
        assert studyflow.notify_user(user, "عنوان", "نص", "/tasks") == 1
        assert calls[0][0] == endpoint and calls[0][1]["Authorization"].startswith("vapid t=")
        assert calls[0][1]["TTL"] == "3600"
        assert anon.get("/push/pending").status_code == 401
        pending = c.get("/push/pending").get_json()
        assert pending["notices"] == [{"title": "عنوان", "body": "نص", "url": "/tasks"}]
        assert c.get("/push/pending").get_json()["notices"] == []                     # ما يتكرر
        r = c.post("/push/test", headers={"X-CSRF-Token": "t", "X-Requested-With": "fetch"})
        assert r.get_json() == {"ok": True, "reached": 1}
        for _i in range(studyflow.MAX_ATTEMPTS):
            r = c.post("/push/test", headers={"X-CSRF-Token": "t"})
        assert r.status_code == 429                                                   # محدود
        for a in store.all("attempts"):
            store.delete("attempts", id=a["id"])
        # التذكير المجدول يوصل للجوال بعد
        before = len(calls)
        store.add("tasks", {"user_id": user["id"], "title": "قريبة", "subject": "علوم", "due_date": "2026-12-16",
                            "due_time": "10:10", "done": False, "created_at": studyflow.now_iso()})
        with studyflow.app.app_context():
            studyflow.run_scheduled_jobs(datetime(2026, 12, 16, 10, 0, tzinfo=studyflow.RIYADH))
        assert len(calls) == before + 1
        assert any("قريبة" in n["title"] for n in c.get("/push/pending").get_json()["notices"])
    with push_box(status=410):                                                        # الاشتراك انتهى: ينمسح
        assert studyflow.notify_user(user, "x", "y") == 0
        assert store.all("push_subs", user_id=user["id"]) == []
    assert studyflow.notify_user(user, "x", "y") == 0                                 # بدون اشتراك
    assert "تنبيهات على الجوال" not in c.get("/account").get_data(as_text=True)       # بدون مفتاح: القسم مخفي

    # ---- الشارات ----
    newbie = client_with_csrf()
    signup(newbie, "badger1")
    badger = store.all("users", username="badger1")[0]
    stats = studyflow.badge_stats(badger["id"], studyflow.local_today())
    assert stats["done"] == 0 and stats["streak"] == 0
    items = studyflow.badge_list(stats, set())
    assert len(items) == len(studyflow.BADGES) and not any(b["earned"] for b in items)
    assert "ابدأ سلسلتك اليوم" in newbie.get("/").get_data(as_text=True)
    today = studyflow.local_today()
    for back in range(3):                                                             # 3 أيام متتالية
        moment = datetime.combine(today - timedelta(days=back), datetime.min.time(), studyflow.RIYADH).replace(hour=5)
        store.add("tasks", {"user_id": badger["id"], "title": f"t{back}", "subject": "s", "done": True,
                            "done_at": moment.isoformat(timespec="seconds"), "created_at": studyflow.now_iso()})
    store.add("focus", {"user_id": badger["id"], "minutes": 60, "created_at": studyflow.now_iso()})
    stats = studyflow.badge_stats(badger["id"], today)
    assert (stats["done"], stats["streak"], stats["best_streak"], stats["early"], stats["focus_minutes"]) == (3, 3, 3, 3, 60)
    page = newbie.get("/badges").get_data(as_text=True)
    assert "شارة جديدة" in page and "بداية نار" in page and "صاحي بدري" in page
    seen = store.get("users", badger["id"])["badges_seen"].split(",")
    assert {"first", "streak3", "early", "focus1h"} <= set(seen) and "done10" not in seen
    assert studyflow.new_badges(store.get("users", badger["id"])) == []               # ما تنعرض مرتين
    store.delete("tasks", user_id=badger["id"])                                       # حتى لو انحذفت المهام...
    kept = studyflow.badge_list(studyflow.badge_stats(badger["id"], today), set(seen))
    assert next(b for b in kept if b["id"] == "streak3")["earned"]                     # ...الشارة تبقى
    progress = next(b for b in kept if b["id"] == "done10")
    assert progress["value"] == 0 and progress["pct"] == 0 and not progress["earned"]
    assert "🏅" in newbie.get("/").get_data(as_text=True)
    store.update("users", badger["id"], lang="en")
    newbie.get("/lang/en")
    assert "Achievements" in newbie.get("/badges").get_data(as_text=True)


def test_brute_force_protection():
    store = studyflow.store()
    for a in store.all("attempts"):
        store.delete("attempts", id=a["id"])
    c = client_with_csrf()
    signup(c, "victim")
    post(c, "/logout")
    alerts = []
    original = mailer.SEND
    saved = {k: os.environ.pop(k, None) for k in ("MAIL_USERNAME", "MAIL_PASSWORD")}
    os.environ["MAIL_USERNAME"], os.environ["MAIL_PASSWORD"] = "site@gmail.com", "app-pass"
    mailer.SEND = lambda sender, password, to, email: alerts.append(email["Subject"])
    try:
        for i in range(studyflow.MAX_ATTEMPTS - 1):
            assert post(c, "/login", username="victim", password=f"guess{i}").status_code == 200
        assert alerts == []                                                                # 4 محاولات: ما فيه تنبيه
        assert post(c, "/login", username="victim", password="guess-last").status_code == 429  # الخامسة: قفل
        assert len(alerts) == 2 and "محاولات دخول كثيرة" in alerts[1]                      # تنبيه للموقع
        assert "محاولات دخول على حسابك" in alerts[0]                                        # وتنبيه لصاحب الحساب
        r = post(c, "/login", username="victim", password="secret1")                        # حتى الصحيحة مقفولة
        assert r.status_code == 429 and "انتظر" in r.get_data(as_text=True)
        assert len(alerts) == 2                                                            # ما يتكرر التنبيه
        assert any(e["action"] == "login_blocked" for e in store.all("logs"))
        # بعد 10 دقائق ينفتح (نحسب الوقت كأنه بعد 11 دقيقة)
        later = datetime.now(timezone.utc) + timedelta(minutes=studyflow.BLOCK_MINUTES + 1)
        with studyflow.app.test_request_context("/"):
            assert studyflow.recent_attempts("user:victim", now=later) == 0
        assert store.all("attempts", key="user:victim") == []                              # المحاولات القديمة انمسحت
        for a in store.all("attempts"):
            store.delete("attempts", id=a["id"])
        assert post(c, "/login", username="victim", password="secret1").status_code == 302  # رجع يدخل عادي
        assert store.all("attempts", key="user:victim") == []                              # الدخول الصحيح يمسحها

        # لوحة المشرف: نفس الحماية + تنبيه
        token_url = "/admin/test-admin-token-1234567890"
        admin = client_with_csrf()
        for i in range(studyflow.MAX_ATTEMPTS - 1):
            assert post(admin, token_url, username="admin", password=f"x{i}").status_code == 401
        assert post(admin, token_url, username="admin", password="x-last").status_code == 401
        assert len(alerts) == 3 and "لوحة المشرف" in alerts[2]
        assert post(admin, token_url, username="admin", password="admin-pass-123").status_code == 429
    finally:
        mailer.SEND = original
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        for a in store.all("attempts"):
            store.delete("attempts", id=a["id"])


if __name__ == "__main__":
    tests = [test_validators, test_cleaners, test_percent_and_sorting, test_days, test_helpers, test_assistant, test_passwords,
             test_new_helpers, test_i18n, test_mailer,
             test_admin_token, test_admin_login, test_csv_store, test_full_flow, test_new_features,
             test_brute_force_protection, test_email_features, test_more_features,
             test_calendar_push_badges]
    for test in tests:
        test()
        print("✓", test.__name__)
    print(f"نجحت كل الاختبارات ({len(tests)})")
