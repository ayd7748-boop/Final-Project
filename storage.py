"""
storage.py — حفظ واسترجاع بيانات StudyFlow.

فيه طريقتان للحفظ، ولهما نفس الدوال بالضبط، فبقية الكود لا يهمه أيهما يعمل:

1) CSVStore      : ملفات CSV داخل مجلد data/ (التشغيل على الجهاز، وهو المطلوب في المنهج).
2) PostgresStore : قاعدة بيانات PostgreSQL مثل Neon (على Vercel، لأن Vercel لا يحفظ الملفات).

الاختيار تلقائي في open_store(): إذا وُجد المتغير DATABASE_URL نستخدم القاعدة، وإلا CSV.
"""
import csv
import json
import os
import threading

# أعمدة كل جدول ونوع كل عمود. أي عمود ناقص يأخذ قيمة فارغة من نوعه.
TABLES = {
    "users": {"id": int, "username": str, "password_hash": str, "created_at": str},
    "subjects": {"id": int, "user_id": int, "name": str, "color": str, "group": str, "created_at": str},
    "tasks": {
        "id": int, "user_id": int, "title": str, "subject": str, "due_date": str,
        "due_time": str, "duration": int,  # وقت المهمة (HH:MM) ومدتها بالدقائق، للجدول
        "priority": str, "done": bool, "created_at": str, "done_at": str,
    },
    "logs": {"id": int, "user_id": int, "username": str, "action": str, "detail": str, "created_at": str},
    "messages": {
        "id": int, "user_id": int, "username": str, "name": str, "email": str, "body": str,
        "created_at": str, "emailed": bool, "email_error": str,
    },
    "focus": {"id": int, "user_id": int, "task_id": int, "task_title": str, "minutes": int, "created_at": str},
    "settings": {"id": int, "key": str, "value": str},
}


def to_type(value, kind):
    """يحوّل قيمة مقروءة (غالبًا نص من CSV) إلى النوع الصحيح.

    مثال: to_type("3", int) -> 3 ، to_type("True", bool) -> True ، to_type("", int) -> 0
    """
    if kind is bool:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("true", "1", "yes")
    if kind is int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0
    return "" if value is None else str(value)


def normalize(table, row):
    """يرجع صفًا فيه كل أعمدة الجدول بأنواعها الصحيحة، ويتجاهل أي عمود غير معروف."""
    columns = TABLES[table]
    return {name: to_type(row.get(name), kind) for name, kind in columns.items()}


def matches(row, where):
    """هل الصف يطابق كل الشروط؟ مثال: matches(task, {"user_id": 1, "done": True})."""
    return all(row.get(key) == value for key, value in where.items())


class CSVStore:
    """حفظ كل جدول في ملف CSV خاص به داخل المجلد folder."""

    def __init__(self, folder):
        """يجهز المجلد folder لملفات CSV (ينشئه إذا ما كان موجود)."""
        self.folder = folder
        self.lock = threading.Lock()  # حتى لا يكتب طلبان في نفس الملف بنفس اللحظة
        os.makedirs(folder, exist_ok=True)

    def _path(self, table):
        """مسار ملف CSV الخاص بالجدول table."""
        return os.path.join(self.folder, f"{table}.csv")

    def _read(self, table):
        """يقرأ كل صفوف الجدول من ملفه ويحوّل كل عمود لنوعه الصحيح. ملف غير موجود = قائمة فاضية."""
        path = self._path(table)
        if not os.path.exists(path):
            return []
        with open(path, newline="", encoding="utf-8") as f:
            return [normalize(table, row) for row in csv.DictReader(f)]

    def _write(self, table, rows):
        """يكتب صفوف الجدول في ملفه بأمان (ملف مؤقت ثم استبدال)."""
        # نكتب في ملف مؤقت ثم نستبدل الأصلي، فلا يتلف الملف لو انقطع التشغيل في النصف
        path = self._path(table)
        temp = path + ".tmp"
        with open(temp, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(TABLES[table]))
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temp, path)

    def all(self, table, **where):
        """كل صفوف الجدول المطابقة للشروط، مرتبة من الأقدم للأحدث."""
        return [row for row in self._read(table) if matches(row, where)]

    def get(self, table, row_id):
        """صف واحد برقمه، أو None."""
        found = self.all(table, id=row_id)
        return found[0] if found else None

    def add(self, table, row):
        """يضيف صفًا جديدًا ويعطيه رقمًا، ويرجعه."""
        with self.lock:
            rows = self._read(table)
            new = normalize(table, row)
            new["id"] = max((r["id"] for r in rows), default=0) + 1
            rows.append(new)
            self._write(table, rows)
            return new

    def update(self, table, row_id, **changes):
        """يعدّل أعمدة صف موجود. يرجع الصف بعد التعديل، أو None إذا لم يوجد."""
        with self.lock:
            rows = self._read(table)
            for row in rows:
                if row["id"] == row_id:
                    row.update(normalize(table, {**row, **changes}))
                    self._write(table, rows)
                    return row
            return None

    def delete(self, table, **where):
        """يحذف كل الصفوف المطابقة، ويرجع عدد المحذوف."""
        if not where:
            raise ValueError("delete يحتاج شرطًا واحدًا على الأقل")
        with self.lock:
            rows = self._read(table)
            kept = [row for row in rows if not matches(row, where)]
            self._write(table, kept)
            return len(rows) - len(kept)


class PostgresStore:
    """نفس دوال CSVStore لكن في PostgreSQL.

    كل الجداول في جدول واحد sf_records: اسم الجدول + رقم + البيانات بصيغة JSON.
    هذا أبسط للمشروع: لا نحتاج نغيّر القاعدة كلما أضفنا عمودًا.
    """

    def __init__(self, url):
        """يتصل بقاعدة PostgreSQL على الرابط url وينشئ الجدول إذا ما كان موجود."""
        import psycopg  # نستورده هنا فقط، فالتشغيل بـ CSV لا يحتاج تثبيته
        from psycopg.types.json import Jsonb

        self.psycopg = psycopg
        self.Jsonb = Jsonb
        self.url = url
        self.conn = None
        self.lock = threading.Lock()
        self._run(
            "CREATE TABLE IF NOT EXISTS sf_records ("
            " id BIGSERIAL PRIMARY KEY, tbl TEXT NOT NULL, data JSONB NOT NULL)"
        )
        self._run("CREATE INDEX IF NOT EXISTS sf_records_tbl ON sf_records (tbl)")

    def _run(self, sql, params=(), fetch=False):
        """ينفّذ أمر SQL ويرجع الصفوف (fetch) أو عدد الصفوف المتأثرة، ويعيد الاتصال مرة إذا انقطع."""
        # نعيد الاتصال مرة واحدة إذا انقطع (يحدث في الاستضافة السحابية بعد فترة خمول)
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.conn is None or self.conn.closed:
                        self.conn = self.psycopg.connect(self.url, autocommit=True)
                    with self.conn.cursor() as cur:
                        cur.execute(sql, params)
                        if fetch:
                            return cur.fetchall()
                        return cur.rowcount
                except self.psycopg.OperationalError:
                    self.conn = None
                    if attempt == 2:
                        raise

    def _where(self, table, where):
        """يحوّل الشروط (مثل user_id=1) إلى جزء WHERE في SQL مع قيمه."""
        where = dict(where)
        sql = "tbl = %s"
        params = [table]
        if "id" in where:
            sql += " AND id = %s"
            params.append(where.pop("id"))
        if where:
            sql += " AND data @> %s"
            params.append(self.Jsonb(where))
        return sql, params

    def _row(self, table, row_id, data):
        """يبني صفًا كاملًا بأنواعه الصحيحة من بيانات JSON ورقمه."""
        row = normalize(table, data)
        row["id"] = row_id
        return row

    def all(self, table, **where):
        """كل صفوف الجدول المطابقة للشروط، مرتبة من الأقدم للأحدث."""
        sql, params = self._where(table, where)
        rows = self._run(f"SELECT id, data FROM sf_records WHERE {sql} ORDER BY id", params, fetch=True)
        return [self._row(table, row_id, data) for row_id, data in rows]

    def get(self, table, row_id):
        """صف واحد برقمه، أو None."""
        found = self.all(table, id=row_id)
        return found[0] if found else None

    def add(self, table, row):
        """يضيف صفًا جديدًا ويرجعه مع رقمه."""
        data = normalize(table, row)
        data.pop("id")
        result = self._run(
            "INSERT INTO sf_records (tbl, data) VALUES (%s, %s) RETURNING id",
            (table, self.Jsonb(data)), fetch=True,
        )
        return self._row(table, result[0][0], data)

    def update(self, table, row_id, **changes):
        """يعدّل أعمدة صف موجود. يرجع الصف بعد التعديل، أو None إذا لم يوجد."""
        current = self.get(table, row_id)
        if current is None:
            return None
        data = normalize(table, {**current, **changes})
        data.pop("id")
        self._run("UPDATE sf_records SET data = %s WHERE tbl = %s AND id = %s", (self.Jsonb(data), table, row_id))
        return self._row(table, row_id, data)

    def delete(self, table, **where):
        """يحذف كل الصفوف المطابقة، ويرجع عدد المحذوف."""
        if not where:
            raise ValueError("delete يحتاج شرطًا واحدًا على الأقل")
        sql, params = self._where(table, where)
        return self._run(f"DELETE FROM sf_records WHERE {sql}", params)


def open_store():
    """يختار طريقة الحفظ حسب البيئة.

    - DATABASE_URL موجود (مثل Neon على Vercel) -> PostgresStore
    - غير موجود -> CSVStore في مجلد data/ بجانب هذا الملف (أو DATA_DIR إن حُدد)
    """
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if url:
        return PostgresStore(url)
    folder = os.environ.get("DATA_DIR")
    if not folder and os.environ.get("VERCEL"):
        # Vercel لا يسمح بالكتابة إلا في /tmp، وتنمسح كل شوي. اربطوا Neon للحفظ الدائم.
        folder = "/tmp/studyflow-data"
    folder = folder or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    return CSVStore(folder)


# فحص سريع: python storage.py
if __name__ == "__main__":
    assert to_type("3", int) == 3
    assert to_type("", int) == 0          # حالة حدّية: نص فارغ
    assert to_type("abc", int) == 0       # مدخل خاطئ
    assert to_type("True", bool) is True
    assert to_type("False", bool) is False
    assert matches({"a": 1, "b": 2}, {"a": 1})
    assert not matches({"a": 1}, {"a": 2})
    print("storage.py: كل الاختبارات نجحت")
