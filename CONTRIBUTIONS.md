# مساهمات الفريق — StudyFlow Team

## محمد — Frontend Developer

### الملفات
| الملف | وظيفته |
|---|---|
| `templates/base.html` | الهيكل المشترك: القائمة الجانبية، رسائل التنبيه، تحميل CSS وJS |
| `templates/dashboard.html` | لوحة التحكم: نسبة الإنجاز، الأرقام، المهام القادمة، المواد |
| `templates/subjects.html` | صفحة المواد: إضافة مادة، بطاقة لكل مادة، حذف |
| `templates/tasks.html` | صفحة المهام: بحث وفلترة، نافذة إضافة مهمة |
| `templates/_macros.html` | سطر المهمة (يُستخدم في صفحتين) |
| `static/css/style.css` | كل التنسيق، يدعم العربية (RTL) والجوال |
| `static/js/main.js` | التفاعل: فلترة فورية، تبديل المهمة بدون تحديث، تأكيد الحذف، النافذة، قائمة الجوال |
| `mock_app.py` | تطبيق تجريبي لاختبار الواجهة قبل جاهزية الـ Backend |
| `FRONTEND_CONTRACT.md` | الاتفاق مع عايض على أسماء الـ routes وشكل البيانات |

### ما تقدمه الواجهة
- لوحة تحكم بشريط تقدم تتحدث أرقامه فورًا عند إكمال مهمة.
- بحث في المهام وفلترة حسب المادة والحالة بدون إعادة تحميل.
- تمييز المهام المتأخرة وعرض التاريخ بكلمات مثل «اليوم» و«غدًا».
- عمل الصفحات بالنماذج العادية حتى لو تعطل JavaScript.
- تصميم متجاوب للجوال، وتنقل بالكيبورد، وتقليل الحركة لمن يفضلها.

### كيف تشغّل الواجهة
```
pip install flask
python mock_app.py
```
ثم افتح `http://127.0.0.1:5000`.

### ملاحظات التوثيق
- اكتب هنا ما عدّلته أو أضفته بنفسك بعد التسليم الأول (صفحة، تحسين، إصلاح خطأ).
- إذا كان الأستاذ يطلب ذكر الاستعانة بأدوات الذكاء الاصطناعي، اذكر هنا أنك استعنت بـ Claude في الكتابة الأولية لهذا الجزء، وما الذي راجعته وعدّلته أنت.
- غيّرت لون الموقع من الأزرق إلى الأخضر في style.css

## رواف — Project Leader & Python Developer

- Developed the Python task management core in `core/tasks.py`.
- Implemented CSV data storage and retrieval in `core/storage.py`.
- Built an interactive command-line interface in `core/cli.py`.
- Added 14 tests covering normal, boundary, and invalid input cases.
- Fixed Python 3.9 password hashing compatibility in `app.py`.
- Tested the CLI workflow, including saving and loading tasks.

## عايض — Backend & Data Developer
(يكتب عايض مساهمته هنا)

---

## إضافات تمت بمساعدة Claude (أداة ذكاء اصطناعي) — يراجعها الفريق

كُتبت هذه الأجزاء بمساعدة Claude. على كل عضو مسؤول عن جزء أن يقرأ الكود ويفهمه ويعدّله، ثم يوثّق هنا ما راجعه أو غيّره بنفسه.

| الملف | ما أضيف |
|---|---|
| `app.py` | التطبيق الحقيقي: حسابات (تسجيل ودخول)، السجل، المجموعات والفرز، صفحة المشرف السرية |
| `storage.py` | الحفظ في CSV وفي PostgreSQL بنفس الدوال |
| `test_app.py` | اختبارات assert |
| `templates/auth.html` و`history.html` و`admin.html` و`guide.html` و`developers.html` و`contact.html` و`error.html` و`_bars.html` | صفحات جديدة |
| `templates/base.html` و`subjects.html` وغيرها | تغيير «المواد» إلى «التصنيفات»، والتذييل، والحساب في القائمة |
| `static/css/style.css` و`static/js/main.js` | تنسيق الصفحات الجديدة، وحماية CSRF، والفرز التلقائي، ونسخ الملخص |
| `static/img/` | لوجو الفريق |
