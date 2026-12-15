"""
test_app.py — اختبارات assert لـ StudyFlow.

لكل دالة: حالة عادية، حالة حدّية، ومدخل خاطئ (كما يطلب المنهج).
التشغيل:
    python test_app.py
تشتغل على ملفات CSV في مجلد مؤقت، فما تلمس بياناتك الحقيقية.
"""
import os
import tempfile
from datetime import date, datetime, timedelta

os.environ.pop("DATABASE_URL", None)
os.environ.pop("POSTGRES_URL", None)
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="studyflow-test-")
os.environ["ADMIN_TOKEN"] = "test-admin-token-1234567890"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin-pass-123"

import re  # noqa: E402
import smtplib  # noqa: E402

import app as studyflow  # noqa: E402
import i18n  # noqa: E402
import mailer  # noqa: E402
from storage import CSVStore, to_type  # noqa: E402
from translations_en import EN  # noqa: E402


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
    files = [os.path.join("templates", f) for f in os.listdir("templates") if f.endswith(".html")] + ["app.py"]
    keys = {m.group(2) for f in files for m in pattern.finditer(open(f, encoding="utf-8").read())}
    keys |= {label for label, _kind in studyflow.ACTIONS.values()} | set(studyflow.MY_ACTIONS.values())
    keys |= set(studyflow.SORTS.values()) | set(studyflow.JS_STRINGS) | {studyflow.DEFAULT_GROUP}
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
    # team_photo: ما فيه صور في المشروع حاليًا
    assert studyflow.team_photo("ayed") is None and studyflow.team_photo("") is None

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


def test_mailer():
    message = {"name": "سارة", "username": "sara", "email": "sara@mail.com", "body": "اقتراح", "created_at": "x"}
    saved = {k: os.environ.pop(k, None) for k in ("MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_TO")}
    try:
        assert mailer.mail_settings() is None
        assert mailer.send_contact_email(message) is False          # بدون إعداد: ما يرسل ولا يتعطل
        assert message["email_error"] == "not_configured"
        os.environ["MAIL_USERNAME"] = "site@gmail.com"
        os.environ["MAIL_PASSWORD"] = "abcd efgh ijkl mnop"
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
            def send_message(self, msg): sent.append(("send", msg["To"]))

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

    r = post(c, "/register", username="tester", password="secret1", confirm="secret1")
    assert r.status_code == 302
    dup = client_with_csrf()
    r = post(dup, "/register", username="TESTER", password="secret1", confirm="secret1")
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

    # كل الصفحات تشتغل بالإنجليزي وبدون نص عربي من الواجهة
    c.get("/lang/en")
    for url in ("/", "/subjects", "/tasks", "/schedule", "/focus", "/history", "/guide", "/contact", "/developers"):
        r = c.get(url)
        assert r.status_code == 200, url
        assert 'dir="ltr"' in r.get_data(as_text=True)
    assert "Weekly schedule" in c.get("/schedule").get_data(as_text=True)
    assert "4:30 PM" in c.get("/schedule").get_data(as_text=True)
    c.get("/lang/ar")

    with c.session_transaction() as sess:
        sess["csrf"] = "t"
    r = c.post(f"/tasks/{tasks[0]['id']}/toggle", headers={"X-Requested-With": "fetch", "X-CSRF-Token": "t"})
    assert r.get_json() == {"ok": True, "done": True}
    assert store.get("tasks", tasks[0]["id"])["done_at"] != ""

    for page in ["/", "/subjects", "/subjects?group=عمل&sort=progress", "/tasks", "/history", "/history?tab=done",
                 "/guide", "/developers", "/contact"]:
        assert c.get(page).status_code == 200, page
    assert "<h3>تقرير الشغل</h3>" in c.get("/subjects?group=عمل").get_data(as_text=True)
    assert "<h3>الرياضيات</h3>" not in c.get("/subjects?group=عمل").get_data(as_text=True)

    # مستخدم ثاني ما يقدر يعدّل مهام الأول
    c2 = client_with_csrf()
    post(c2, "/register", username="other", password="secret1", confirm="secret1")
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


if __name__ == "__main__":
    tests = [test_validators, test_cleaners, test_percent_and_sorting, test_days, test_helpers, test_i18n, test_mailer,
             test_admin_token, test_admin_login, test_csv_store, test_full_flow]
    for test in tests:
        test()
        print("✓", test.__name__)
    print(f"نجحت كل الاختبارات ({len(tests)})")
