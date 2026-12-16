"""
i18n.py — لغات StudyFlow (العربية والإنجليزية).

الفكرة بسيطة: النص العربي هو الأصل، ونكتبه في الكود والقوالب داخل _("...").
إذا كانت لغة الزائر الإنجليزية نرجع ترجمته من قاموس EN (في translations_en.py)،
وإذا ما لقينا ترجمة نرجع النص العربي نفسه (فما ينكسر شي).

    _("المهام")                              -> "Tasks"
    _("أهلًا {name}", name="Sara")           -> "Hi Sara"

اختبار test_app.py يتأكد أن كل نص داخل _() له ترجمة إنجليزية.
"""
from datetime import timedelta

from flask import g, has_app_context

from translations_en import EN

LANGS = {"ar": {"name": "العربية", "dir": "rtl"}, "en": {"name": "English", "dir": "ltr"}}
DEFAULT_LANG = "ar"

MONTHS = {
    "ar": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
           "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}
WEEKDAYS = {  # يبدأ من الاثنين مثل date.weekday()
    "ar": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
}


def current_lang():
    """لغة الطلب الحالي (أو الإيميل اللي ينكتب الحين)، أو العربية إذا ما فيه."""
    if has_app_context():
        return g.get("lang") or DEFAULT_LANG
    return DEFAULT_LANG


def pick_lang(cookie_value, accept_languages=None):
    """يختار اللغة: من الكوكي إن كانت صحيحة، وإلا من لغة المتصفح، وإلا العربية."""
    if cookie_value in LANGS:
        return cookie_value
    if accept_languages is not None:
        best = accept_languages.best_match(list(LANGS))
        if best:
            return best
    return DEFAULT_LANG


def gettext(text, **values):
    """يترجم النص للغة الحالية، ويعبّي القيم مثل {name}."""
    if current_lang() == "en":
        text = EN.get(text, text)
    return text.format(**values) if values else text


_ = gettext


def count_label(n, kind="task"):
    """عدد مع الكلمة الصحيحة: «مهمة واحدة»، «مهمتان»، «3 مهام»، «11 مهمة» / "1 task", "3 tasks"."""
    if current_lang() == "en":
        word = {"task": "task", "minute": "minute", "session": "session", "day": "day"}[kind]
        return f"{n} {word}" if n == 1 else f"{n} {word}s"
    forms = {
        "task": ("مهمة واحدة", "مهمتان", "مهام", "مهمة"),
        "minute": ("دقيقة واحدة", "دقيقتان", "دقائق", "دقيقة"),
        "session": ("جلسة واحدة", "جلستان", "جلسات", "جلسة"),
        "day": ("يوم واحد", "يومين", "أيام", "يومًا"),
    }[kind]
    if n == 0:
        return f"0 {forms[2]}"                       # «0 مهام»
    if n == 1:
        return forms[0]
    if n == 2:
        return forms[1]
    if 3 <= n <= 10:
        return f"{n} {forms[2]}"
    return f"{n} {forms[3]}"


def day_label(day, today):
    """«اليوم» أو «أمس» أو تاريخ مثل «13 ديسمبر» / "Today", "Yesterday", "13 Dec"."""
    if day == today:
        return _("اليوم")
    if day == today - timedelta(days=1):
        return _("أمس")
    text = f"{day.day} {MONTHS[current_lang()][day.month - 1]}"
    return text if day.year == today.year else f"{text} {day.year}"


def time_label(moment):
    """وقت مثل «3:05 م» / "3:05 PM". يقبل datetime أو time."""
    hour = moment.hour % 12 or 12
    if current_lang() == "en":
        return f"{hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"
    return f"{hour}:{moment.minute:02d} {'ص' if moment.hour < 12 else 'م'}"


def weekday_name(day):
    """اسم يوم الأسبوع للتاريخ day بلغة الصفحة، مثل «الثلاثاء» أو "Tue"."""
    return WEEKDAYS[current_lang()][day.weekday()]


def month_name(month):
    """اسم الشهر رقم month (1-12) بلغة الصفحة، مثل «ديسمبر» أو "Dec"."""
    return MONTHS[current_lang()][month - 1]
