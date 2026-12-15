/* ==========================================================
   StudyFlow — main.js
   كل الأكواد هنا عادية (Vanilla JavaScript) بدون مكتبات.
   الفكرة: الصفحات تعمل بدون JavaScript (نماذج عادية)،
   والـ JS يضيف سرعة وراحة فوقها.
   ========================================================== */
'use strict';

const $  = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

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
    return date.toLocaleDateString('ar-SA-u-ca-gregory-nu-latn', options);
  } catch (err) {
    return date.toDateString();
  }
}

// يحوّل التاريخ إلى كلمة مفهومة: اليوم / غدًا / أو تاريخ قصير
function describeDue(text) {
  const date = parseISO(text);
  const diff = Math.round((date - todayStart()) / DAY_MS);
  if (diff === 0) return 'اليوم';
  if (diff === 1) return 'غدًا';
  if (diff === -1) return 'أمس';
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

    label.textContent = (overdue ? 'متأخرة: ' : '') + describeDue(due);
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
    let line = `${done} من ${tasks.length} مكتملة`;
    if (visible !== tasks.length) line += `، المعروض ${visible}`;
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
      const message = form.dataset.confirm || 'هل أنت متأكد من الحذف؟';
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
        button.textContent = 'تم النسخ ✓';
      } catch (err) {
        window.prompt('انسخ الملخص:', text);
      }
      setTimeout(() => (button.textContent = original), 2000);
    });
  });
}

/* ---------- تشغيل كل شيء ---------- */
initMobileNav();
initFlashMessages();
initForms();
initFilters();
initTaskDialog();
initAutoSubmit();
initCopyButtons();
refreshDueDates();
showTodayLabel();
