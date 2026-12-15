# اتفاق الواجهة والـ Backend (محمد ↔ عايض)

هذا الملف يحدد ما تتوقعه القوالب من Flask. إذا حافظ الـ Backend على هذه الأسماء والصيغ، تعمل الواجهة بدون أي تعديل.
مثال جاهز يعمل: `mock_app.py` (بيانات وهمية في الذاكرة). انسخ منه شكل الـ routes واستبدل البيانات بملفات CSV.

## 1) أسماء الـ routes (مهمة: القوالب تستخدمها في `url_for`)

| اسم الدالة (endpoint) | الرابط | الطريقة | القالب / ما يُرسل |
|---|---|---|---|
| `dashboard` | `/` | GET | `dashboard.html` مع `stats` و`upcoming_tasks` و`subjects` |
| `subjects` | `/subjects` | GET | `subjects.html` مع `subjects` |
| `tasks` | `/tasks` | GET | `tasks.html` مع `tasks` و`subjects` |
| `add_subject` | `/subjects/add` | POST | الحقول: `name`, `color` ثم redirect إلى `subjects` |
| `delete_subject` | `/subjects/<int:subject_id>/delete` | POST | redirect إلى `subjects` |
| `add_task` | `/tasks/add` | POST | الحقول: `title`, `subject`, `due_date`, `priority` ثم redirect إلى `tasks` |
| `toggle_task` | `/tasks/<int:task_id>/toggle` | POST | انظر القسم 3 |
| `delete_task` | `/tasks/<int:task_id>/delete` | POST | redirect إلى الصفحة السابقة |

## 2) شكل البيانات

**مهمة (task)**: قاموس يحتوي
- `id` رقم صحيح
- `title` نص
- `subject` اسم المادة (نص، نفس اسم المادة في قائمة المواد)
- `due_date` نص بصيغة `YYYY-MM-DD`، أو نص فارغ إن لم يوجد تاريخ
- `priority` واحدة من: `high` أو `medium` أو `low`
- `done` قيمة منطقية `True/False` (انتبه: عند القراءة من CSV تأتي نصًا، حوّلها قبل الإرسال)

**مادة (subject)**: قاموس يحتوي
- `id` رقم صحيح
- `name` نص
- `color` لون بصيغة `#RRGGBB`
- `task_count` و`done_count` (اختياريان، لكن بدونهما يظهر `0/0` في صفحة المواد)

**stats** (للوحة التحكم): `{"subjects": 4, "total": 6, "done": 2, "pending": 4}`

**upcoming_tasks**: قائمة مهام غير مكتملة مرتبة بالتاريخ (يكفي أول 5).

## 3) تبديل حالة المهمة (`toggle_task`)

الواجهة ترسل الطلب بـ JavaScript وفيه الهيدر `X-Requested-With: fetch`.
- إذا وُجد الهيدر: أرجع `jsonify(ok=True, done=<الحالة الجديدة>)`.
- إذا لم يوجد (JavaScript معطل): أرجع `redirect(request.referrer or url_for('tasks'))`.

## 4) رسائل التنبيه

استخدم `flash("النص", "success")` أو `flash("النص", "error")`. تظهر تلقائيًا أعلى الصفحة وتختفي بعد ثوانٍ.

## 5) أعمدة CSV المقترحة

- `subjects.csv`: `id,name,color`
- `tasks.csv`: `id,title,subject,due_date,priority,done`
