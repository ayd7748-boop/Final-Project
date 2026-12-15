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

import app as studyflow  # noqa: E402
from storage import CSVStore, to_type  # noqa: E402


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
    assert c.get("/").status_code == 302                           # لازم تسجيل دخول
    assert c.post("/register", data={"username": "x"}).status_code == 400  # بدون رمز CSRF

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
    post(c, "/logout")
    assert c.get("/").status_code == 302


if __name__ == "__main__":
    tests = [test_validators, test_cleaners, test_percent_and_sorting, test_days, test_admin_token, test_admin_login, test_csv_store, test_full_flow]
    for test in tests:
        test()
        print("✓", test.__name__)
    print(f"نجحت كل الاختبارات ({len(tests)})")
