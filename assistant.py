"""
assistant.py — المساعد الذكي في StudyFlow.

مساعد مكتوب بـ Python فقط (بدون ذكاء اصطناعي خارجي): يقرأ مهام المستخدم وجلسات تركيزه،
ويستخدم قواعد واضحة (if / elif / else وحلقات) عشان:
  1) يقترح أهم مهمة تسويها الحين ولماذا            -> suggest_next
  2) يرتب لك يومك في الساعات الفاضية               -> plan_day
  3) يعطيك ملاحظات ونصائح عن إنجازك               -> insights
  4) يفهم سؤالك (بالعربي أو الإنجليزي) ويرد عليه   -> detect_intent و answer

كل شي يصير داخل الموقع، وما تطلع أي بيانات لأي جهة.
كل الدوال هنا «نقية»: تاخذ البيانات وترجع نتيجة، فسهل نختبرها في test_app.py.

شكل البيانات اللي يحتاجها المساعد (القاموس data):
    {
      "tasks":  [مهمة, ...]       كل مهمة: id, title, subject, due_date, due_time, duration, priority, done
                                   (ومعها done_local: وقت الإنجاز المحلي إن وُجد)
      "focus":  [جلسة, ...]       كل جلسة: minutes, local (وقتها المحلي)
      "subjects": [تصنيف, ...]    كل تصنيف: name
      "now":    datetime          الوقت الحالي بتوقيت الرياض
    }
"""
import re
from collections import Counter
from datetime import date, datetime, timedelta

from i18n import _, count_label, day_label, time_label, weekday_name

PRIORITY_POINTS = {"high": 30, "medium": 20, "low": 10}
DEFAULT_MINUTES = {"high": 60, "medium": 45, "low": 30}   # مدة المهمة اللي ما لها مدة، حسب أولويتها
DAY_START, DAY_END = 8 * 60, 22 * 60                       # الخطة من 8 الصبح إلى 10 بالليل (بالدقائق)
BREAK_MINUTES = 10                                         # راحة بين كل مهمتين في الخطة
SLOT_STEP = 15                                             # الخطة تبدأ على أقرب ربع ساعة


# ---------- 1) أدوات صغيرة ----------
def normalize_text(text):
    """يوحّد النص عشان نفهم السؤال: حروف صغيرة، بدون تشكيل، وأ/إ/آ -> ا ، ى -> ي ، ة -> ه.

    مثال: normalize_text("وش أسوّي الحين؟") -> "وش اسوي الحين"
    """
    text = (text or "").lower()
    text = re.sub(r"[ً-ْـ]", "", text)          # التشكيل والتطويل
    text = re.sub(r"[أإآ]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه").replace("ئ", "ي").replace("ؤ", "و")
    text = re.sub(r"[^\w\s]", " ", text)                       # علامات الترقيم
    return " ".join(text.split())


def minutes_of_day(hhmm):
    """«14:30» -> 870. يرجع None إذا الوقت فاضي أو غلط."""
    match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", hhmm or "")
    if not match:
        return None
    return int(match.group(1)) * 60 + int(match.group(2))


def clock(minutes):
    """870 -> «2:30 م» / "2:30 PM" (دقائق من بداية اليوم إلى وقت مقروء)."""
    return time_label(datetime(2000, 1, 1, (minutes // 60) % 24, minutes % 60))


def hhmm(minutes):
    """870 -> "14:30" (الصيغة اللي تنحفظ في المهمة)."""
    return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"


def due_day(task):
    """تاريخ تسليم المهمة ككائن date، أو None إذا ما لها تاريخ أو التاريخ غلط."""
    try:
        return date.fromisoformat(task.get("due_date") or "")
    except ValueError:
        return None


def task_minutes(task):
    """كم دقيقة تاخذ المهمة: مدتها إذا محددة، وإلا حسب أولويتها (عالية 60، متوسطة 45، منخفضة 30)."""
    if task.get("duration", 0) > 0:
        return task["duration"]
    return DEFAULT_MINUTES.get(task.get("priority"), 45)


def pending(tasks):
    """المهام غير المنجزة فقط."""
    return [t for t in tasks if not t.get("done")]


# ---------- 2) الأولوية: أي مهمة أهم؟ ----------
# شرح رواف: كل مهمة تحصل على نقاط حسب أولويتها وموعدها.
# المتأخرة 100 نقطة أو أكثر، ومهمة اليوم 60، ومهمة الغد 40، والمساعد يقترح المهمة صاحبة أعلى نقاط.
def task_score(task, now):
    """رقم يقيس أهمية المهمة الحين (كل ما كبر كانت أهم)، أو None إذا المهمة منجزة.

    القواعد: المتأخرة أولًا، ثم اللي اليوم (وأكثر لو وقتها قرّب)، ثم بكرة، ثم هالأسبوع،
    وتنضاف نقاط الأولوية (عالية 30، متوسطة 20، منخفضة 10).
    """
    if task.get("done"):
        return None
    score = PRIORITY_POINTS.get(task.get("priority"), 20)
    day = due_day(task)
    if day is None:
        return score
    days_left = (day - now.date()).days
    if days_left < 0:
        score += 100 + min(-days_left, 10) * 2          # متأخرة: كل ما تأخرت أكثر زادت
    elif days_left == 0:
        score += 60
        start = minutes_of_day(task.get("due_time"))
        if start is not None:
            until = start - (now.hour * 60 + now.minute)
            if 0 <= until <= 120:
                score += 25                               # تبدأ خلال ساعتين
    elif days_left == 1:
        score += 40
    elif days_left <= 3:
        score += 25
    elif days_left <= 7:
        score += 10
    return score


def score_reason(task, now):
    """جملة قصيرة تشرح ليش المهمة مهمة الحين."""
    day = due_day(task)
    high = task.get("priority") == "high"
    if day is None:
        return _("أولويتها عالية.") if high else _("ما لها موعد، فتقدر تخلصها براحتك.")
    days_left = (day - now.date()).days
    if days_left < 0:
        late = -days_left
        return _("متأخرة {n}.", n=count_label(late, "day"))
    if days_left == 0:
        start = minutes_of_day(task.get("due_time"))
        if start is not None and start < now.hour * 60 + now.minute:
            return _("كان موعدها اليوم الساعة {time} وفات.", time=clock(start))
        if start is not None:
            return _("موعدها اليوم الساعة {time}.", time=clock(start))
        return _("موعد تسليمها اليوم.")
    if days_left == 1:
        return _("موعد تسليمها بكرة.")
    return _("موعد تسليمها بعد {n}.", n=count_label(days_left, "day"))


def ranked(tasks, now):
    """المهام غير المنجزة مرتبة من الأهم للأقل أهمية."""
    scored = [(task_score(t, now), t) for t in pending(tasks)]
    scored.sort(key=lambda pair: (-pair[0], pair[1].get("due_date") or "9999", pair[1].get("id", 0)))
    return [t for _score, t in scored]


# ---------- 3) اقتراح: وش أسوي الحين؟ ----------
def upcoming_timed(tasks, now, within=60):
    """أقرب مهمة لها وقت اليوم وتبدأ خلال within دقيقة، أو None."""
    now_min = now.hour * 60 + now.minute
    best = None
    for t in pending(tasks):
        start = minutes_of_day(t.get("due_time"))
        if due_day(t) == now.date() and start is not None and 0 <= start - now_min <= within:
            if best is None or start < minutes_of_day(best["due_time"]):
                best = t
    return best


def suggest_next(tasks, now):
    """يقترح أهم مهمة الحين. يرجع قاموس {task, reason, soon} أو None إذا ما فيه مهام باقية.

    soon = مهمة لها وقت تبدأ خلال ساعة (تنبيه)، أو None.
    """
    order = ranked(tasks, now)
    if not order:
        return None
    best = order[0]
    soon = upcoming_timed(tasks, now)
    if soon is not None and soon is best:
        soon = None
    return {"task": best, "reason": score_reason(best, now), "soon": soon}


# ---------- 4) خطة اليوم ----------
def busy_slots(tasks, day):
    """فترات المهام اللي لها وقت في اليوم day: [(بداية، نهاية، مهمة)] مرتبة."""
    slots = []
    for t in pending(tasks):
        start = minutes_of_day(t.get("due_time"))
        if due_day(t) == day and start is not None:
            slots.append((start, start + task_minutes(t), t))
    return sorted(slots, key=lambda s: s[0])


def first_free(start, length, busy):
    """أول وقت يبدأ من start ويكفي length دقيقة بدون ما يتعارض مع أي فترة في busy."""
    moved = True
    while moved:
        moved = False
        for b_start, b_end, _task in busy:
            if start < b_end and start + length > b_start:   # تعارض
                start = b_end + BREAK_MINUTES
                moved = True
    return start


def plan_day(tasks, now, day_start=DAY_START, day_end=DAY_END):
    """يرتب المهام اللي ما لها وقت في الساعات الفاضية من اليوم.

    - إذا باقي من اليوم أقل من ساعة، يخطط لبكرة من الصبح.
    - المهام المرشحة: المتأخرة (حتى لو كان لها وقت قديم فات)، واللي موعدها خلال يومين بدون وقت،
      والعالية الأولوية بدون موعد.
    - يحترم المهام اللي لها وقت أصلًا، ويحط راحة 10 دقائق بين كل مهمتين.
    يرجع قاموس: {day, items: [{task, start, end, fixed}], left: عدد المهام اللي ما لقت مكان}.
    """
    now_min = now.hour * 60 + now.minute
    day = now.date()
    start = max(day_start, -(-now_min // SLOT_STEP) * SLOT_STEP)   # أقرب ربع ساعة جاية
    if day_end - start < 60:
        day += timedelta(days=1)
        start = day_start
    busy = busy_slots(tasks, day)
    items = [{"task": t, "start": s, "end": e, "fixed": True} for s, e, t in busy if e > start]

    candidates = []
    for t in ranked(tasks, now):
        d = due_day(t)
        overdue = d is not None and d < day
        if t.get("due_time") and not overdue:
            continue                                   # لها وقت جاي أصلًا، نحترمه
        if d is None:
            if t.get("priority") == "high":
                candidates.append(t)
        elif (d - day).days <= 2:
            candidates.append(t)

    cursor, left = start, 0
    for t in candidates:
        length = task_minutes(t)
        begin = first_free(cursor, length, busy)
        if begin + length > day_end:
            left += 1
            continue
        items.append({"task": t, "start": begin, "end": begin + length, "fixed": False})
        busy.append((begin, begin + length, t))
        busy.sort(key=lambda s: s[0])
        cursor = begin + length + BREAK_MINUTES
    items.sort(key=lambda item: item["start"])
    return {"day": day, "items": items, "left": left}


# ---------- 5) ملاحظات ونصائح ----------
def best_focus_hour(focus):
    """الساعة اللي تركز فيها أكثر (حسب مجموع الدقائق)، أو None إذا ما فيه جلسات."""
    minutes = Counter()
    for f in focus:
        minutes[f["local"].hour] += f["minutes"]
    if not minutes:
        return None
    return minutes.most_common(1)[0][0]


def insights(tasks, focus, now):
    """قائمة ملاحظات قصيرة عن إنجاز المستخدم (5 كحد أقصى). كل عنصر: (النوع، النص)."""
    today = now.date()
    notes = []
    total = len(tasks)
    done = [t for t in tasks if t.get("done")]
    if total == 0:
        return [("info", _("ما عندك مهام بعد. أضف مهامك وأنا أحللها لك."))]

    rate = round(len(done) * 100 / total)
    if rate >= 70:
        notes.append(("good", _("ممتاز! أنجزت {pct}% من مهامك.", pct=rate)))
    elif rate >= 40:
        notes.append(("info", _("أنجزت {pct}% من مهامك. كمّل، قربت!", pct=rate)))
    else:
        notes.append(("tip", _("أنجزت {pct}% بس من مهامك. جرّب تبدأ بمهمة صغيرة عشان تتحمس.", pct=rate)))

    overdue = [t for t in pending(tasks) if due_day(t) and due_day(t) < today]
    if overdue:
        notes.append(("warn", _("عندك {n} متأخرة. حدد لها موعد جديد أو خلّصها اليوم.", n=count_label(len(overdue)))))

    # هالأسبوع مقارنة بالأسبوع اللي قبله
    this_week = sum(1 for t in done if t.get("done_local") and (today - t["done_local"].date()).days < 7)
    last_week = sum(1 for t in done if t.get("done_local") and 7 <= (today - t["done_local"].date()).days < 14)
    if this_week > last_week and last_week:
        notes.append(("good", _("أنجزت هالأسبوع {a} مقابل {b} الأسبوع اللي قبله. تقدّم واضح!", a=this_week, b=last_week)))
    elif this_week < last_week:
        notes.append(("tip", _("إنجازك هالأسبوع ({a}) أقل من الأسبوع اللي قبله ({b}). جلسة تركيز وحدة اليوم تفرق.", a=this_week, b=last_week)))

    hour = best_focus_hour(focus)
    if hour is not None:
        notes.append(("info", _("أكثر وقت تركز فيه حول الساعة {time}. حط مهامك الصعبة فيه.", time=clock(hour * 60))))
    elif pending(tasks):
        notes.append(("tip", _("ما جربت مؤقت التركيز للحين. 25 دقيقة بس تساعدك تبدأ.")))

    days = Counter(t["done_local"].date().weekday() for t in done if t.get("done_local"))
    if len(done) >= 3 and days:
        best_day = days.most_common(1)[0][0]
        name = weekday_name(today - timedelta(days=(today.weekday() - best_day) % 7))
        notes.append(("info", _("أكثر يوم تنجز فيه هو {day}.", day=name)))

    by_subject = Counter(t["subject"] for t in pending(tasks))
    if by_subject:
        subject, count = by_subject.most_common(1)[0]
        if count >= 3:
            notes.append(("tip", _("تصنيف «{name}» فيه أكثر مهام باقية ({n}). ابدأ فيه.", name=subject, n=count)))
    return notes[:5]


# ---------- 6) فهم السؤال ----------
INTENTS = [  # الترتيب مهم: أول نية تطابق هي اللي تُختار
    ("thanks", ["شكرا", "يعطيك العافيه", "مشكور", "thanks", "thank you", "thx"]),
    ("help", ["كيف", "طريقه", "وش تقدر", "ايش تقدر", "وش تسوي", "مساعده", "how", "help", "what can you"]),
    ("overdue", ["متاخر", "فاتت", "فات موعد", "overdue", "late"]),
    ("plan", ["رتب", "خطه", "خطط", "نظم يومي", "plan", "organize", "organise"]),
    ("next", ["وش اسوي", "ايش اسوي", "وش اذاكر", "ابدا باي", "وش ابدا", "التاليه", "اقترح", "what should i", "what next",
              "next", "suggest", "start with"]),
    ("tomorrow", ["بكره", "بكرا", "غدا", "tomorrow"]),
    ("today", ["اليوم", "today"]),
    ("week", ["الاسبوع", "هالاسبوع", "week"]),
    ("progress", ["كم باقي", "باقي", "كم انجزت", "انجزت", "نسبه", "تقدمي", "progress", "left", "remaining", "how many", "done"]),
    ("focus", ["تركيز", "ركزت", "بومودورو", "focus", "pomodoro"]),
    ("tips", ["نصيحه", "نصايح", "نصيحتك", "حلل", "تحليل", "ملاحظات", "tips", "tip", "advice", "insight", "analy"]),
    ("greeting", ["هلا", "السلام", "مرحبا", "اهلين", "hi", "hello", "hey"]),
]

HELP_TOPICS = [  # (الموضوع، كلمات تدل عليه). المؤقت قبل الجدول لأن «موقت» فيها «وقت»
    ("focus", ["موقت", "تركيز", "بومودورو", "timer", "focus", "pomodoro"]),
    ("task", ["مهمه", "مهام", "task"]),
    ("category", ["تصنيف", "مجموعه", "categor", "group"]),
    ("schedule", ["جدول", "وقت", "schedul", "time"]),
    ("language", ["لغه", "انجليزي", "عربي", "languag", "english", "arabic"]),
    ("password", ["كلمه المرور", "باسورد", "password"]),
]


def has_word(text, keyword):
    """هل keyword موجودة في text ككلمة (أو بداية كلمة)؟ عشان «hi» ما تطابق «this».

    الكلمات القصيرة (3 حروف أو أقل) لازم تكون كلمة كاملة، عشان «hi» ما تطابق «high».
    وتقبل قبل الكلمة: و/ف/ب/ل و «ال»، مثل «المتأخر».
    """
    end = r"($|\s)" if len(keyword) <= 3 else ""
    prefix = r"(^|\s)([وفبل]?(ال)?)?"                          # «المتأخر» و«والمهام» و«بالجدول»
    return re.search(prefix + re.escape(keyword) + end, text) is not None


def detect_intent(question, subjects=()):
    """يفهم وش يبي المستخدم من سؤاله. يرجع (النية، معلومة إضافية).

    أمثلة: "وش أسوي الحين؟" -> ("next", None) ، "كيف أضيف مهمة" -> ("help", "task")
           "وش باقي في الرياضيات" -> ("subject", "الرياضيات") ، "" -> ("empty", None)
    """
    text = normalize_text(question)
    if not text:
        return ("empty", None)
    for name, words in INTENTS:
        if any(has_word(text, normalize_text(w)) for w in words):
            if name == "help":
                for topic, topic_words in HELP_TOPICS:
                    if any(normalize_text(w) in text for w in topic_words):
                        return ("help", topic)
                return ("help", None)
            if name == "greeting" and len(text.split()) > 4:
                continue                                  # «السلام عليكم وش عندي اليوم» -> نكمل نبحث
            if name in ("today", "progress", "week", "tomorrow", "overdue"):
                for s in subjects:                        # «وش باقي في الرياضيات» -> سؤال عن تصنيف
                    if normalize_text(s) and normalize_text(s) in text:
                        return ("subject", s)
            return (name, None)
    for s in subjects:
        if normalize_text(s) and normalize_text(s) in text:
            return ("subject", s)
    return ("unknown", None)


# ---------- 7) الرد ----------
def task_line(task, today):
    """وصف قصير للمهمة: التصنيف والموعد والوقت. مثل «الرياضيات · بكرة · 4:30 م»."""
    parts = [task.get("subject", "")]
    day = due_day(task)
    if day:
        diff = (day - today).days
        parts.append(_("غدًا") if diff == 1 else day_label(day, today) if diff <= 0 else
                     f"{weekday_name(day)} {day.day}")
    start = minutes_of_day(task.get("due_time"))
    if start is not None:
        parts.append(clock(start))
    return " · ".join(p for p in parts if p)


def tasks_on(tasks, day):
    """مهام يوم معيّن غير المنجزة: اللي لها وقت أولًا بالترتيب، ثم الباقي."""
    found = [t for t in pending(tasks) if due_day(t) == day]
    return sorted(found, key=lambda t: (minutes_of_day(t.get("due_time")) is None,
                                        minutes_of_day(t.get("due_time")) or 0))


def reply(text, tasks=(), links=(), today=None, notes=(), plan=None):
    """يبني رد المساعد بشكل موحّد يعرضه القالب."""
    return {"text": text, "tasks": [{"task": t, "line": task_line(t, today)} for t in tasks] if today else [],
            "links": list(links), "notes": list(notes), "plan": plan}


def answer(question, data):
    """يرد على سؤال المستخدم. data = {tasks, focus, subjects, now}. يرجع قاموس الرد (انظر reply)."""
    tasks, focus, now = data["tasks"], data["focus"], data["now"]
    today = now.date()
    subjects = [s["name"] for s in data.get("subjects", [])]
    intent, extra = detect_intent(question, subjects)
    left = pending(tasks)

    if intent == "empty":
        return reply(_("اكتب سؤالك، أو اختر من الاقتراحات تحت."))
    if intent == "thanks":
        return reply(_("العفو! أنا هنا متى ما احتجتني. 💪"))
    if intent == "greeting":
        return reply(_("هلا والله! عندك {n} باقية. تبيني أقترح لك وش تبدأ فيه؟", n=count_label(len(left))),
                     links=[("ask", _("وش أسوي الحين؟"))])

    if intent == "next":
        suggestion = suggest_next(tasks, now)
        if suggestion is None:
            return reply(_("ما عندك مهام باقية 🎉 أضف مهمة جديدة أو ارتح شوي."), links=[("tasks", _("أضف مهمة"))])
        t = suggestion["task"]
        text = _("أقترح تبدأ في «{title}». {reason}", title=t["title"], reason=suggestion["reason"])
        if suggestion["soon"]:
            s = suggestion["soon"]
            text += " " + _("وانتبه: عندك «{title}» الساعة {time}.", title=s["title"],
                            time=clock(minutes_of_day(s["due_time"])))
        return reply(text, [t], [("focus", _("ابدأ جلسة تركيز عليها"), t["id"])], today)

    if intent == "plan":
        plan = plan_day(tasks, now)
        if not plan["items"]:
            return reply(_("ما لقيت مهام أرتبها. المهام اللي موعدها قريب كلها لها وقت أو خلصت 👍"),
                         links=[("schedule", _("افتح الجدول"))])
        which = (_("اليوم") if plan["day"] == today else _("بكرة")).lower()   # lower للإنجليزي داخل الجملة
        text = _("هذي خطتي لك {day}:", day=which)
        if plan["left"]:
            text += " " + _("(وفيه {n} ما لقيت لها وقت)", n=count_label(plan["left"]))
        return reply(text, plan=plan, today=today)

    if intent == "overdue":
        late = [t for t in ranked(tasks, now) if due_day(t) and due_day(t) < today]
        if not late:
            return reply(_("ما عندك ولا مهمة متأخرة. كفو! 👏"))
        return reply(_("عندك {n} متأخرة:", n=count_label(len(late))), late[:8],
                     [("ask", _("رتب لي يومي"))], today)

    if intent in ("today", "tomorrow"):
        day = today if intent == "today" else today + timedelta(days=1)
        found = tasks_on(tasks, day)
        word = (_("اليوم") if intent == "today" else _("بكرة")).lower()
        if not found:
            return reply(_("ما عندك مهام {day}. 😌", day=word), links=[("tasks", _("أضف مهمة"))])
        return reply(_("عندك {day} {n}:", day=word, n=count_label(len(found))), found, [("schedule", _("افتح الجدول"))], today)

    if intent == "week":
        end = today + timedelta(days=6)
        found = [t for t in ranked(tasks, now) if due_day(t) and today <= due_day(t) <= end]
        found.sort(key=lambda t: (t["due_date"], t.get("due_time") or "99"))
        if not found:
            return reply(_("ما عندك مهام في الأيام السبعة الجاية."), links=[("schedule", _("افتح الجدول"))])
        return reply(_("في الأيام السبعة الجاية عندك {n}:", n=count_label(len(found))), found[:10],
                     [("schedule", _("افتح الجدول"))], today)

    if intent == "progress":
        total, done = len(tasks), len(tasks) - len(left)
        if total == 0:
            return reply(_("ما عندك مهام بعد."), links=[("tasks", _("أضف مهمة"))])
        done_today = sum(1 for t in tasks if t.get("done_local") and t["done_local"].date() == today)
        return reply(_("أنجزت {done} من {total} ({pct}%)، وباقي لك {left}. واليوم أنجزت {today}.",
                       done=done, total=total, pct=round(done * 100 / total), left=count_label(len(left)),
                       today=count_label(done_today)))

    if intent == "focus":
        today_min = sum(f["minutes"] for f in focus if f["local"].date() == today)
        week_min = sum(f["minutes"] for f in focus if (today - f["local"].date()).days < 7)
        text = _("ركزت اليوم {a}، وفي آخر 7 أيام {b}.", a=count_label(today_min, "minute"), b=count_label(week_min, "minute"))
        hour = best_focus_hour(focus)
        if hour is not None:
            text += " " + _("وأكثر وقت تركز فيه حول الساعة {time}.", time=clock(hour * 60))
        return reply(text, links=[("focus", _("ابدأ جلسة تركيز"), None)])

    if intent == "tips":
        return reply(_("هذي ملاحظاتي عن إنجازك:"), notes=insights(tasks, focus, now))

    if intent == "subject":
        found = [t for t in ranked(tasks, now) if t["subject"] == extra]
        if not found:
            return reply(_("ما عندك مهام باقية في «{name}». 👌", name=extra))
        return reply(_("في «{name}» باقي لك {n}:", name=extra, n=count_label(len(found))), found[:8],
                     [("tasks", _("كل المهام"))], today)

    if intent == "help":
        return reply(*help_answer(extra))

    return reply(_("ما فهمت سؤالك 🤔 جرّب تسألني: وش أسوي الحين؟ وش عندي اليوم؟ رتب لي يومي، أو كيف أضيف مهمة؟"))


def help_answer(topic):
    """شرح استخدام الموقع حسب الموضوع. يرجع (النص، الروابط)."""
    if topic == "task":
        return (_("من صفحة المهام اضغط «مهمة جديدة»، واكتب العنوان واختر التصنيف. تقدر تحط تاريخ ووقت ومدة عشان تطلع في الجدول."),
                [("tasks", _("افتح المهام"))])
    if topic == "category":
        return (_("من صفحة التصنيفات اكتب اسم التصنيف واختر مجموعة ولون، واضغط «إضافة تصنيف». لازم يكون عندك تصنيف قبل ما تضيف مهمة."),
                [("subjects", _("افتح التصنيفات"))])
    if topic == "schedule":
        return (_("أي مهمة لها تاريخ ووقت تطلع في صفحة الجدول في يومها وساعتها. وأنا أقدر أرتب لك المهام اللي ما لها وقت: قل «رتب لي يومي»."),
                [("schedule", _("افتح الجدول"))])
    if topic == "focus":
        return (_("افتح مؤقت التركيز، اختر المهمة واضغط «ابدأ». 25 دقيقة تركيز ثم 5 راحة، وكل جلسة تنحفظ."),
                [("focus", _("افتح المؤقت"), None)])
    if topic == "language":
        return (_("اضغط زر 🌐 في القائمة عشان تبدّل بين العربي والإنجليزي."), [])
    if topic == "password":
        return (_("حاليًا ما فيه استرجاع تلقائي لكلمة المرور. راسلنا من «تواصل معنا» باسم المستخدم."),
                [("contact", _("تواصل معنا"))])
    return (_("أقدر أقترح عليك وش تسوي الحين، وأرتب يومك، وأقول لك وش عندك اليوم أو بكرة أو المتأخر، وكم أنجزت، وأعطيك نصائح. وأشرح لك كيف تستخدم الموقع."),
            [("ask", _("وش أسوي الحين؟")), ("ask", _("رتب لي يومي"))])


SUGGESTED_QUESTIONS = ["وش أسوي الحين؟", "وش عندي اليوم؟", "رتب لي يومي", "وش المتأخر؟",
                       "كم باقي لي؟", "عطني نصايح", "كيف أضيف مهمة؟"]


def suggested_questions():
    """أسئلة جاهزة تظهر كأزرار، بلغة الصفحة."""
    return [_(q) for q in SUGGESTED_QUESTIONS]

