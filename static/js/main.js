/* ==========================================================
   StudyFlow — main.js
   كل الأكواد هنا عادية (Vanilla JavaScript) بدون مكتبات.
   الفكرة: الصفحات تعمل بدون JavaScript (نماذج عادية)،
   والـ JS يضيف سرعة وراحة فوقها.
   ========================================================== */
'use strict';

const $  = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

/* ---------- 0) اللغة ---------- */
// الصفحة ترسل النصوص مترجمة في window.SF_I18N. t('اليوم') -> 'Today' بالإنجليزي.
const LANG = document.documentElement.lang || 'ar';
function t(text, values = {}) {
  const out = (window.SF_I18N && window.SF_I18N[text]) || text;
  return out.replace(/\{(\w+)\}/g, (_, key) => (key in values ? values[key] : `{${key}}`));
}

/* ---------- 1) التواريخ ---------- */
const DAY_MS = 24 * 60 * 60 * 1000;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

function todayStart() {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  return d;
}

// "2026-12-20" ← كائن تاريخ بتوقيت الجهاز (بدون مشاكل المناطق الزمنية)
function parseISO(text) {
  const [y, m, d] = text.split('-').map(Number);
  return new Date(y, m - 1, d);
}

function formatDate(date, options) {
  try {
    return date.toLocaleDateString(LANG === 'en' ? 'en-GB' : 'ar-SA-u-ca-gregory-nu-latn', options);
  } catch (err) {
    return date.toDateString();
  }
}

// يحوّل التاريخ إلى كلمة مفهومة: اليوم / غدًا / أو تاريخ قصير
function describeDue(text) {
  const date = parseISO(text);
  const diff = Math.round((date - todayStart()) / DAY_MS);
  if (diff === 0) return t('اليوم');
  if (diff === 1) return t('غدًا');
  if (diff === -1) return t('أمس');
  return formatDate(date, { day: 'numeric', month: 'long' });
}

// يكتب التاريخ بشكل مقروء ويلوّن المتأخر
function refreshDueDates() {
  $$('.task').forEach((task) => {
    const due = task.dataset.due;
    const label = $('.due', task);
    if (!label || !ISO_DATE.test(due)) return;

    const isDone = task.dataset.done === 'true';
    const overdue = !isDone && parseISO(due) < todayStart();

    label.textContent = (overdue ? t('متأخرة: ') : '') + describeDue(due);
    label.classList.toggle('overdue', overdue);
  });
}

function showTodayLabel() {
  const label = $('#today-label');
  if (label) label.textContent = formatDate(new Date(), { weekday: 'long', day: 'numeric', month: 'long' });
}

/* ---------- 2) قائمة الجوال ---------- */
function initMobileNav() {
  const button = $('#menu-btn');
  const sidebar = $('#sidebar');
  if (!button || !sidebar) return;

  button.addEventListener('click', () => {
    const open = sidebar.classList.toggle('open');
    button.setAttribute('aria-expanded', String(open));
  });
}

/* ---------- 3) رسائل التنبيه تختفي تلقائيًا ---------- */
function initFlashMessages() {
  $$('.flash').forEach((message) => {
    setTimeout(() => {
      message.classList.add('hide');
      setTimeout(() => message.remove(), 300);
    }, 4500);
  });
}

/* ---------- 4) فلترة المهام (بحث + تصنيف + حالة) ---------- */
function applyFilters() {
  const list = $('#task-list');
  if (!list) return;

  const text = $('#filter-q').value.trim().toLowerCase();
  const subject = $('#filter-subject').value;
  const status = $('#filter-status').value;

  const tasks = $$('.task', list);
  let visible = 0;
  let done = 0;

  tasks.forEach((task) => {
    const isDone = task.dataset.done === 'true';
    if (isDone) done++;

    const matchText = !text || task.dataset.title.includes(text);
    const matchSubject = !subject || task.dataset.subject === subject;
    const matchStatus = status === 'all' || (status === 'done' ? isDone : !isDone);

    const show = matchText && matchSubject && matchStatus;
    task.hidden = !show;
    if (show) visible++;
  });

  $('#filter-empty').hidden = visible !== 0;
  list.hidden = visible === 0;

  const counter = $('#task-count');
  if (counter) {
    let line = t('{done} من {total} مكتملة', { done, total: tasks.length });
    if (visible !== tasks.length) line += t('، المعروض {shown}', { shown: visible });
    counter.textContent = line;
  }
}

function initFilters() {
  if (!$('#task-list')) return;

  // لو جاء المستخدم من صفحة التصنيفات: /tasks?subject=الرياضيات
  const wanted = new URLSearchParams(location.search).get('subject');
  if (wanted) $('#filter-subject').value = wanted;

  ['#filter-q', '#filter-subject', '#filter-status'].forEach((id) => {
    $(id).addEventListener('input', applyFilters);
  });
  applyFilters();
}

/* ---------- 5) تبديل حالة المهمة بدون إعادة تحميل ---------- */
function setDone(task, done) {
  task.classList.toggle('is-done', done);
  task.dataset.done = String(done);
  $('.check', task).setAttribute('aria-pressed', String(done));

  refreshDueDates();
  applyFilters();
  bumpDashboard(done ? 1 : -1);
}

// في لوحة التحكم: نعدّل الأرقام مباشرة بعد كل تبديل
function bumpDashboard(delta) {
  const hero = $('#hero-fill');
  if (!hero) return;

  const read = (name) => Number(($(`[data-stat="${name}"]`) || {}).textContent) || 0;
  const write = (name, value) => $$(`[data-stat="${name}"]`).forEach((el) => (el.textContent = value));

  const total = read('total');
  const done = Math.max(0, Math.min(total, read('done') + delta));
  const percent = total ? Math.round((done / total) * 100) : 0;

  write('done', done);
  write('pending', total - done);
  write('percent', percent);

  hero.style.setProperty('--p', percent + '%');
  hero.parentElement.setAttribute('aria-valuenow', String(percent));
}

/* رسالة صغيرة تطلع فوق الصفحة وتختفي (للشارات والتنبيهات) */
function showToast(text, ms = 8000) {
  const box = $('.flashes') || Object.assign(document.createElement('div'), { className: 'flashes' });
  if (!box.isConnected) ($('.content') || document.body).prepend(box);
  const p = Object.assign(document.createElement('p'), { className: 'flash flash-success reminder-toast', textContent: text });
  box.append(p);
  setTimeout(() => { p.classList.add('hide'); setTimeout(() => p.remove(), 300); }, ms);
}

// شرح محمد: عندما يضغط المستخدم على الدائرة، نرسل الطلب للخادم عن طريق fetch بدون تحديث الصفحة،
// ثم نغير شكل المهمة مباشرة. وإذا فشل الطلب، نرسل النموذج بالطريقة العادية.
async function toggleTask(form) {
  const task = form.closest('.task');
  try {
    const response = await fetch(form.action, {
      method: 'POST',
      headers: {
        'X-Requested-With': 'fetch',
        Accept: 'application/json',
        'X-CSRF-Token': ($('meta[name="csrf-token"]') || {}).content || '',
      },
    });
    if (!response.ok) throw new Error('bad status');
    const data = await response.json();
    setDone(task, Boolean(data.done));
    (data.badges || []).forEach((name) => showToast(t('🏅 شارة جديدة: {name}').replace('{name}', name)));
    if (data.repeated) setTimeout(() => location.reload(), 1500); // مهمة متكررة: انضافت المرة الجاية
  } catch (err) {
    form.submit(); // احتياط: لو فشل الطلب نرسل النموذج بالطريقة العادية
  }
}

/* ---------- 6) النماذج: تبديل، حذف بتأكيد، تنظيف النص ---------- */
function initForms() {
  document.addEventListener('submit', (event) => {
    const form = event.target;

    if (form.matches('.js-toggle-form')) {
      event.preventDefault();
      toggleTask(form);
      return;
    }

    if (form.matches('.js-delete-form')) {
      const message = form.dataset.confirm || t('هل أنت متأكد من الحذف؟');
      if (!window.confirm(message)) event.preventDefault();
      return;
    }

    if (form.matches('.js-validate-form')) {
      // لا نقبل نصًا فارغًا أو مسافات فقط
      $$('[data-required]', form).forEach((input) => {
        input.value = input.value.trim();
        if (!input.value) {
          event.preventDefault();
          input.setCustomValidity(input.dataset.required);
          input.reportValidity();
          input.addEventListener('input', () => input.setCustomValidity(''), { once: true });
        }
      });
    }
  });
}

/* ---------- 7) نافذة إضافة مهمة ---------- */
function initTaskDialog() {
  const dialog = $('#task-dialog');
  if (!dialog) return;

  const open = () => {
    dialog.showModal();
    $('input[name="title"]', dialog).focus();
  };

  $$('[data-open-dialog]').forEach((button) => button.addEventListener('click', open));
  $$('[data-close-dialog]', dialog).forEach((button) => button.addEventListener('click', () => dialog.close()));

  // الضغط على الخلفية المعتمة يغلق النافذة
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });

  // /tasks?new=1 يفتح النافذة مباشرة (زر "مهمة جديدة" في لوحة التحكم)
  if (new URLSearchParams(location.search).get('new') === '1') open();
}

/* ---------- 8) الترتيب والفلاتر تتطبق مباشرة عند الاختيار ---------- */
function initAutoSubmit() {
  $$('select[data-autosubmit]').forEach((select) => {
    select.addEventListener('change', () => select.form.submit());
  });
}

/* ---------- 9) زر نسخ ملخص الإحصائيات (صفحة المشرف) ---------- */
function initCopyButtons() {
  $$('[data-copy]').forEach((button) => {
    button.addEventListener('click', async () => {
      const text = $(button.dataset.copy).value;
      const original = button.textContent;
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = t('تم النسخ ✓');
      } catch (err) {
        window.prompt(t('انسخ الملخص:'), text);
      }
      setTimeout(() => (button.textContent = original), 2000);
    });
  });
}

/* ---------- 10) مؤقت التركيز (بومودورو) ---------- */
// الوقت يُحسب من ساعة الجهاز (مو بعدّ الثواني)، فيبقى دقيق حتى لو انتقلت لتبويب ثاني.
function initFocusTimer() {
  const root = $('#focus');
  if (!root) return;

  const KEY = 'studyflow-focus-settings';
  const tabs = $$('.mode-tab', root);
  const timeLabel = $('#focus-time');
  const modeLabel = $('#focus-mode-label');
  const roundLabel = $('#focus-round');
  const startBtn = $('#focus-start');
  const fill = $('#dial-fill');
  const taskSelect = $('#focus-task');
  const names = { focus: t('تركيز'), short: t('استراحة قصيرة'), long: t('استراحة طويلة') };

  // الإعدادات تنحفظ في المتصفح
  let settings = { focus: 25, short: 5, long: 15, sound: true, auto: false };
  try { settings = { ...settings, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch (err) { /* بدون حفظ */ }
  const saveSettings = () => { try { localStorage.setItem(KEY, JSON.stringify(settings)); } catch (err) { /* تجاهل */ } };

  let mode = 'focus';
  let total = settings.focus * 60;   // طول الجلسة بالثواني
  let remaining = total;
  let endsAt = null;                 // وقت الانتهاء (ms) أثناء التشغيل
  let ticker = null;
  let rounds = 0;                    // عدد جلسات التركيز المكتملة في هذي الزيارة

  const pad = (n) => String(n).padStart(2, '0');
  const fmt = (s) => `${pad(Math.floor(s / 60))}:${pad(Math.floor(s % 60))}`;

  function render() {
    timeLabel.textContent = fmt(Math.ceil(remaining));
    modeLabel.textContent = names[mode];
    root.dataset.mode = mode;
    fill.style.strokeDashoffset = String(1000 - (1000 * (total - remaining)) / total);
    roundLabel.textContent = rounds ? `🍅 × ${rounds}` : '';
    document.title = endsAt ? `${fmt(Math.ceil(remaining))} · ${names[mode]}` : t('StudyFlow · تركيز');
  }

  function setMode(next, keepRunning = false) {
    mode = next;
    total = Math.max(1, Number(settings[mode]) || 1) * 60;
    remaining = total;
    tabs.forEach((tab) => {
      const on = tab.dataset.mode === mode;
      tab.classList.toggle('is-on', on);
      tab.setAttribute('aria-selected', String(on));
    });
    if (!keepRunning) stop();
    render();
  }

  function stop() {
    clearInterval(ticker);
    ticker = null;
    endsAt = null;
    startBtn.textContent = remaining < total ? t('كمّل') : t('ابدأ');
    root.classList.remove('is-running');
  }

  function run() {
    endsAt = Date.now() + remaining * 1000;
    startBtn.textContent = t('إيقاف مؤقت');
    root.classList.add('is-running');
    clearInterval(ticker);
    ticker = setInterval(tick, 250);
    tick();
  }

  function tick() {
    remaining = Math.max(0, (endsAt - Date.now()) / 1000);
    render();
    if (remaining <= 0) finish();
  }

  function beep() {
    if (!settings.sound) return;
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.35, 0.7].forEach((delay) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.frequency.value = 880;
        gain.gain.setValueAtTime(0.0001, ctx.currentTime + delay);
        gain.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + delay + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + delay + 0.3);
        osc.connect(gain).connect(ctx.destination);
        osc.start(ctx.currentTime + delay);
        osc.stop(ctx.currentTime + delay + 0.32);
      });
    } catch (err) { /* بدون صوت */ }
  }

  function toast(text) {
    const box = $('.flashes') || Object.assign(document.createElement('div'), { className: 'flashes' });
    if (!box.isConnected) $('.content').prepend(box);
    const p = Object.assign(document.createElement('p'), { className: 'flash flash-success', textContent: text });
    box.append(p);
    setTimeout(() => { p.classList.add('hide'); setTimeout(() => p.remove(), 300); }, 4500);
  }

  async function logSession(minutes) {
    const body = new URLSearchParams({ minutes: String(minutes), task_id: taskSelect.value || '' });
    try {
      const response = await fetch(root.dataset.logUrl, {
        method: 'POST',
        headers: {
          'X-Requested-With': 'fetch',
          'X-CSRF-Token': ($('meta[name="csrf-token"]') || {}).content || '',
          'Content-Type': 'application/x-www-form-urlencoded',
        },
        body,
      });
      if (!response.ok) throw new Error('bad status');
      const todayMinutes = $('#today-minutes');
      const todaySessions = $('#today-sessions');
      if (todayMinutes) todayMinutes.textContent = Number(todayMinutes.textContent) + minutes;
      if (todaySessions) todaySessions.textContent = Number(todaySessions.textContent) + 1;
      toast(t('تم حفظ الجلسة: {minutes} دقيقة', { minutes }));
    } catch (err) {
      toast(t('ما قدرنا نحفظ الجلسة. تأكد من الإنترنت.'));
    }
  }

  function finish(skipped = false) {
    const wasFocus = mode === 'focus';
    const minutes = Math.round((total - remaining) / 60);
    stop();
    if (!skipped) beep();
    if (wasFocus) {
      if (minutes >= 1) logSession(minutes);
      if (!skipped) {
        rounds += 1;
        toast(t('انتهت جلسة التركيز! خذ استراحة.'));
      }
      setMode(rounds && rounds % 4 === 0 ? 'long' : 'short');
    } else {
      if (!skipped) toast(t('انتهت الاستراحة. يلا نركز!'));
      setMode('focus');
    }
    if (settings.auto && !skipped) run();
  }

  startBtn.addEventListener('click', () => (endsAt ? stop() : run()));
  $('#focus-reset').addEventListener('click', () => setMode(mode));
  $('#focus-skip').addEventListener('click', () => finish(true));
  tabs.forEach((tab) => tab.addEventListener('click', () => setMode(tab.dataset.mode)));

  $$('[data-setting]', root).forEach((input) => {
    input.value = settings[input.dataset.setting];
    input.addEventListener('change', () => {
      const value = Math.round(Number(input.value));
      const max = Number(input.max) || 180;
      settings[input.dataset.setting] = Math.min(max, Math.max(1, value || 1));
      input.value = settings[input.dataset.setting];
      saveSettings();
      if (!endsAt && input.dataset.setting === mode) setMode(mode);
    });
  });
  const sound = $('#set-sound');
  const auto = $('#set-auto');
  sound.checked = settings.sound;
  auto.checked = settings.auto;
  sound.addEventListener('change', () => { settings.sound = sound.checked; saveSettings(); });
  auto.addEventListener('change', () => { settings.auto = auto.checked; saveSettings(); });

  // تنبيه قبل إغلاق الصفحة والمؤقت شغّال
  window.addEventListener('beforeunload', (event) => {
    if (endsAt && mode === 'focus') event.preventDefault();
  });

  // مسافة = تشغيل/إيقاف (إذا ما كنت تكتب في حقل)
  document.addEventListener('keydown', (event) => {
    if (event.code !== 'Space' || event.target.closest('input, select, textarea, button, summary')) return;
    event.preventDefault();
    startBtn.click();
  });

  setMode('focus');
}

/* ---------- 11) محادثة المساعد الذكي ---------- */
// بدون JavaScript: النموذج يفتح الصفحة من جديد مع الجواب. مع JavaScript: الجواب ينضاف بدون تحديث.
function initAssistantChat() {
  /* دائرة المساعد العائمة: تفتح نافذة محادثة صغيرة في أي صفحة */
  const widget = $('#ai-widget');
  if (!widget) return;
  const bubble = $('#ai-bubble', widget);
  const panel = $('#ai-panel', widget);
  const log = $('#ai-log', widget);
  const form = $('#ai-form', widget);
  const input = $('#ai-q', widget);

  function setOpen(open) {
    panel.hidden = !open;
    bubble.setAttribute('aria-expanded', String(open));
    widget.classList.toggle('is-open', open);
    if (open) { log.scrollTop = log.scrollHeight; setTimeout(() => input.focus(), 50); }
  }

  async function ask(question) {
    question = question.trim();
    if (!question) return;
    setOpen(true);
    const mine = Object.assign(document.createElement('div'), { className: 'msg msg-user' });
    mine.append(Object.assign(document.createElement('p'), { textContent: question }));
    const typing = Object.assign(document.createElement('div'), { className: 'msg msg-bot is-typing' });
    typing.append(Object.assign(document.createElement('p'), { textContent: t('المساعد يكتب…') }));
    log.append(mine, typing);
    log.scrollTop = log.scrollHeight;
    try {
      const response = await fetch(`${form.dataset.askUrl}?q=${encodeURIComponent(question)}`, {
        headers: { 'X-Requested-With': 'fetch', Accept: 'application/json' },
      });
      if (!response.ok) throw new Error('bad status');
      const data = await response.json();
      typing.remove();
      // الرد HTML جاهز من القالب (والنصوص فيه محمية من Flask). نشيل سؤال المستخدم المكرر منه.
      const box = document.createElement('div');
      box.innerHTML = data.html;
      box.querySelectorAll('.msg-user').forEach((el) => el.remove());
      log.append(...box.childNodes);
    } catch (err) {
      typing.querySelector('p').textContent = t('ما قدرت أرد الحين. حاول مرة ثانية.');
      typing.classList.remove('is-typing');
    }
    log.scrollTop = log.scrollHeight;
  }

  bubble.addEventListener('click', () => setOpen(panel.hidden));
  $('#ai-close', widget).addEventListener('click', () => { setOpen(false); bubble.focus(); });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && !panel.hidden) setOpen(false); });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    ask(input.value);
    input.value = '';
  });
  // الأسئلة الجاهزة، وروابط «اسأل» داخل الردود، وأي زر فيه data-open-assistant
  document.addEventListener('click', (event) => {
    const opener = event.target.closest('[data-open-assistant]');
    if (opener) { event.preventDefault(); setOpen(true); return; }
    const chip = event.target.closest('#ai-widget [data-ask], #ai-log a[href*="/assistant?q="]');
    if (!chip) return;
    event.preventDefault();
    ask(chip.dataset.ask || new URL(chip.href, location.href).searchParams.get('q') || '');
  });
  if (location.hash === '#assistant') setOpen(true);
}

/* ---------- 12) تنبيهات المهام قبل موعدها ---------- */
// كل دقيقة نسأل السيرفر: فيه مهمة تبدأ خلال 15 دقيقة؟ إذا فيه، نطلع رسالة في الصفحة،
// وإذا المستخدم سمح بالإشعارات، يطلع إشعار من المتصفح حتى لو كان في تبويب ثاني.
function initReminders() {
  const url = window.SF_REMINDERS;
  if (!url) return;
  const KEY = 'studyflow-reminded';
  let shown = {};
  try { shown = JSON.parse(sessionStorage.getItem(KEY) || '{}'); } catch (err) { /* بدون حفظ */ }

  const button = $('#notify-btn');
  if (button && 'Notification' in window && Notification.permission === 'default') {
    button.hidden = false;
    button.addEventListener('click', async () => {
      await enablePush();
      button.hidden = true;
    });
  }
  // سمح بالتنبيهات قبل: نتأكد إن الجهاز مشترك (بدون ما نسأله مرة ثانية)
  if ('Notification' in window && Notification.permission === 'granted') enablePush({ quiet: true });

  const toast = (text) => showToast(text, 12000);

  async function check() {
    try {
      const response = await fetch(url, { headers: { 'X-Requested-With': 'fetch' } });
      if (!response.ok) return;
      const data = await response.json();
      data.tasks.forEach((task) => {
        if (shown[task.id]) return;
        shown[task.id] = true;
        const text = t('⏰ «{title}» تبدأ الساعة {time} (بعد {min} دقيقة)', { title: task.title, time: task.time, min: task.in });
        toast(text);
        if ('Notification' in window && Notification.permission === 'granted') {
          try { new Notification('StudyFlow', { body: text }); } catch (err) { /* بعض الجوالات ما تدعمه */ }
        }
      });
      try { sessionStorage.setItem(KEY, JSON.stringify(shown)); } catch (err) { /* تجاهل */ }
    } catch (err) { /* بدون إنترنت: نجرب الدقيقة الجاية */ }
  }

  check();
  setInterval(check, 60 * 1000);
}

/* ---------- تنبيهات على الجوال (Web Push) ---------- */
function base64ToBytes(text) {
  const raw = atob((text + '='.repeat((4 - (text.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
}

const csrfHeader = () => ({ 'X-CSRF-Token': ($('meta[name="csrf-token"]') || {}).content || '',
                            'X-Requested-With': 'fetch', 'Content-Type': 'application/json' });

/* يطلب الإذن، ويشترك في الـ push، ويرسل الاشتراك للموقع. يرجع true إذا تم. */
async function enablePush({ quiet = false } = {}) {
  const key = window.SF_PUSH_KEY;
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const installed = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (!key || !('serviceWorker' in navigator) || !('PushManager' in window)) {
    if (!quiet) showToast(ios && !installed ? t('على الآيفون: ثبّت التطبيق أول (مشاركة ← إضافة إلى الشاشة الرئيسية)، وبعدين فعّل التنبيهات منه.')
                                            : t('ما قدرنا نفعّل التنبيهات. تأكد إنك سمحت لها من إعدادات المتصفح.'));
    return false;
  }
  try {
    if (Notification.permission !== 'granted' && (await Notification.requestPermission()) !== 'granted') throw new Error('denied');
    const registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
    await navigator.serviceWorker.ready;
    let sub = await registration.pushManager.getSubscription();
    if (!sub) sub = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: base64ToBytes(key) });
    const response = await fetch('/push/subscribe', { method: 'POST', headers: csrfHeader(), body: JSON.stringify({ endpoint: sub.endpoint }) });
    if (!response.ok) throw new Error('server');
    if (!quiet) showToast(t('🔔 فعّلنا التنبيهات على هالجهاز.'));
    return true;
  } catch (err) {
    if (!quiet) showToast(t('ما قدرنا نفعّل التنبيهات. تأكد إنك سمحت لها من إعدادات المتصفح.'));
    return false;
  }
}

function initPushPanel() {
  const enable = $('#push-enable');
  const test = $('#push-test');
  const status = $('#push-status');
  if (!enable) return;
  const refresh = async () => {
    try {
      const reg = await navigator.serviceWorker.getRegistration('/');
      const sub = reg && (await reg.pushManager.getSubscription());
      if (sub && Notification.permission === 'granted') status.textContent = t('التنبيهات مفعّلة على هالجهاز ✓');
    } catch (err) { /* المتصفح ما يدعم */ }
  };
  refresh();
  enable.addEventListener('click', async () => { if (await enablePush()) refresh(); });
  test.addEventListener('click', async () => {
    const response = await fetch(test.dataset.url, { method: 'POST', headers: csrfHeader() }).catch(() => null);
    const data = response ? await response.json().catch(() => ({})) : {};
    if (response && response.status === 429) showToast(t('انتظر شوي وجرب مرة ثانية.'));
    else showToast(data.ok ? t('أرسلنا تنبيه تجربة ✓') : t('ما وصل التنبيه. فعّل التنبيهات على هالجهاز أول.'));
  });
}

/* ---------- تطبيق على الجوال (PWA) ---------- */
function initApp() {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => { /* المتصفح ما يدعمه: عادي */ });
  }
  const button = $('#install-btn');
  if (!button) return;
  let prompt = null;
  window.addEventListener('beforeinstallprompt', (event) => {   // كروم وأندرويد: نعرض زر «ثبّت التطبيق»
    event.preventDefault();
    prompt = event;
    button.hidden = false;
  });
  button.addEventListener('click', async () => {
    if (prompt) {
      prompt.prompt();
      await prompt.userChoice.catch(() => null);
      prompt = null;
      button.hidden = true;
    } else {
      alert(t('على الآيفون: اضغط زر المشاركة ثم «إضافة إلى الشاشة الرئيسية».'));
    }
  });
  // آيفون ما يدعم beforeinstallprompt: نعرض الزر مع الشرح إذا الموقع مو مثبّت
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const installed = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (ios && !installed) button.hidden = false;
  window.addEventListener('appinstalled', () => { button.hidden = true; });
}

/* ---------- تشغيل كل شيء ---------- */
initMobileNav();
initFlashMessages();
initForms();
initFilters();
initTaskDialog();
initAutoSubmit();
initCopyButtons();
initFocusTimer();
initAssistantChat();
initReminders();
initApp();
initPushPanel();
refreshDueDates();
showTodayLabel();
