/* ==========================================================
   StudyFlow — landing.js
   صفحة التعريف: مشهد ثلاثي الأبعاد (Three.js) يتحرك مع التمرير ويحكي القصة:
     0 البداية: بطاقات مهام عائمة
     1 الفوضى: البطاقات متطايرة في كل مكان
     2 رتّب:   تتجمع في أكوام حسب لون التصنيف
     3 خطّط:   تصطف في جدول أسبوعي (7 أيام)
     4 ركّز:   تدور حول حلقة المؤقت
     5 أنجز:   تصير شريط إنجاز يتعبى بلون قلم التحديد
     6 النهاية: البطاقات المنجزة تطفو بهدوء
   كل حالة = مكان ودوران لكل بطاقة + مكان الكاميرا. التمرير ينقلنا بين الحالات بسلاسة.
   لو المتصفح ما يدعم WebGL أو المستخدم يفضّل تقليل الحركة، الصفحة تشتغل بدون المشهد.
   ========================================================== */
import * as THREE from 'three';

const canvas = document.getElementById('scene');
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const rtl = document.documentElement.dir === 'rtl';
const side = rtl ? -1 : 1; // المشهد يكون في الجهة المقابلة للنص
const STAGE = side * 2.6;   // مركز «المسرح» اللي تصير فيه الحركة، بعيد عن النص

/* ---------- الألوان (نفس ألوان الموقع، ونسخة ليلية للوضع الداكن) ---------- */
const themeAttr = document.documentElement.dataset.theme;
const DARK = themeAttr === 'dark' || (!themeAttr && window.matchMedia('(prefers-color-scheme: dark)').matches);
const C = DARK
  ? { paper: 0x0e1420, card: '#1c2638', cardLine: '#2f3b55', text: '#e8edf5', lines: '#3d4a66', ring: '#8a96ad',
      edge: 0x26324a, track: 0x2a3550, grid1: 0x243049, grid2: 0x1a2336, sky: 0x8090b0, ground: 0x0e1420, light: 1.4 }
  : { paper: 0xf4f6fa, card: '#ffffff', cardLine: '#DCE2EC', text: '#172033', lines: '#C5CCD8', ring: '#5A667A',
      edge: 0xe7ebf2, track: 0xdce2ec, grid1: 0xd5dbe6, grid2: 0xe3e8f0, sky: 0xffffff, ground: 0xdfe6f2, light: 2.2 };
const PAPER = C.paper;
const INK = C.text;
const MARK = '#FFE066';
const FLOW = 0x0ca678;
const TAGS = ['#0CA678', '#3B5BDB', '#C2255C', '#F08C00'];

/* ---------- أدوات صغيرة ---------- */
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (t) => t * t * (3 - 2 * t);
const lerp = (a, b, t) => a + (b - a) * t;
// رقم عشوائي ثابت (نفس النتيجة كل مرة) عشان المشهد ما يتغير مع كل تحميل
let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
const spread = (n) => (rand() * 2 - 1) * n;

function webglAvailable() {
  try {
    const test = document.createElement('canvas');
    return !!(window.WebGLRenderingContext && (test.getContext('webgl2') || test.getContext('webgl')));
  } catch (err) {
    return false;
  }
}

/* ---------- رسم وجه البطاقة (ورقة مهمة) ---------- */
function cardTexture(color, done) {
  const c = document.createElement('canvas');
  c.width = 320;
  c.height = 200;
  const g = c.getContext('2d');
  const r = 22;
  g.fillStyle = C.card;
  g.beginPath();
  g.roundRect(4, 4, 312, 192, r);
  g.fill();
  g.strokeStyle = C.cardLine;
  g.lineWidth = 4;
  g.stroke();
  // شريط لون التصنيف
  g.fillStyle = color;
  g.beginPath();
  g.roundRect(rtl ? 286 : 14, 22, 18, 156, 9);
  g.fill();
  // دائرة الإنجاز
  const cx = rtl ? 252 : 68;
  g.lineWidth = 6;
  g.strokeStyle = done ? '#0CA678' : C.ring;
  g.fillStyle = '#0CA678';
  g.beginPath();
  g.arc(cx, 62, 20, 0, Math.PI * 2);
  if (done) g.fill();
  g.stroke();
  if (done) {
    g.strokeStyle = '#fff';
    g.beginPath();
    g.moveTo(cx - 9, 62);
    g.lineTo(cx - 2, 70);
    g.lineTo(cx + 10, 54);
    g.stroke();
  }
  // سطور العنوان (مع تحديد أصفر للمنجزة)
  const x0 = rtl ? 40 : 104;
  if (done) {
    g.fillStyle = MARK;
    g.fillRect(x0 - 6, 50, 182, 26);
  }
  g.fillStyle = INK;
  g.fillRect(x0, 56, 170, 14);
  g.fillStyle = C.lines;
  g.fillRect(x0, 108, 200, 10);
  g.fillRect(x0, 134, 140, 10);
  g.fillStyle = color;
  g.globalAlpha = 0.25;
  g.beginPath();
  g.roundRect(x0, 156, 80, 22, 11);
  g.fill();
  g.globalAlpha = 1;
  const texture = new THREE.CanvasTexture(c);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

/* ---------- الحالات: وين تكون كل بطاقة في كل فصل ---------- */
const COUNT = 42;

function buildStates(count) {
  const states = [];
  const make = (fn) => states.push(Array.from({ length: count }, (_, i) => fn(i)));

  // 0) البداية: كتلة عائمة بجانب العنوان
  make(() => ({
    p: [STAGE + spread(1.9), spread(1.7) + 0.2, spread(2) - 1],
    r: [spread(0.6), spread(0.9), spread(0.5)],
    s: 1,
  }));
  // 1) الفوضى: متطايرة في كل مكان
  make(() => ({
    p: [spread(8), spread(4.5), spread(5) - 2],
    r: [spread(Math.PI), spread(Math.PI), spread(Math.PI)],
    s: 1,
  }));
  // 2) رتّب: أربع أكوام حسب اللون
  make((i) => {
    const tag = i % TAGS.length;
    const level = Math.floor(i / TAGS.length);
    return {
      p: [STAGE + (rtl ? 1.5 - tag : tag - 1.5) * 1.5, -1.2 + level * 0.09, 0],
      r: [-Math.PI / 2 + 0.02 * spread(1), 0, spread(0.12)],
      s: 0.8,
    };
  });
  // 3) خطّط: جدول أسبوعي 7 أعمدة × 6 صفوف
  make((i) => {
    const col = i % 7;
    const row = Math.floor(i / 7);
    const x = (rtl ? 3 - col : col - 3) * 0.76;
    return { p: [STAGE + x, 1.45 - row * 0.56, 0], r: [0, 0, 0], s: 0.45 };
  });
  // 4) ركّز: تدور حول حلقة المؤقت
  make((i) => {
    const a = (i / count) * Math.PI * 2;
    const radius = 2.35 + (i % 3) * 0.28;
    return {
      p: [STAGE + Math.cos(a) * radius, Math.sin(a) * radius, -0.6 + (i % 2) * 0.4],
      r: [0, 0, a + Math.PI / 2],
      s: 0.42,
      orbit: true,
    };
  });
  // 5) أنجز: شريط إنجاز أفقي
  make((i) => {
    const col = i % 14;
    const row = Math.floor(i / 14);
    const x = (rtl ? 6.5 - col : col - 6.5) * 0.37;
    return { p: [STAGE + x, -0.1 + row * 0.3, 0.3], r: [0, 0, 0], s: 0.27, done: true };
  });
  // 6) النهاية: المنجزة تطفو بهدوء في الخلف، حول النص (مو فوقه)
  make((i) => {
    const a = (i / count) * Math.PI * 2 + spread(0.15);
    const ring = 4.6 + rand() * 2.2;
    return {
      p: [Math.cos(a) * ring * 1.35, Math.sin(a) * ring * 0.62, -4 + spread(1.5)],
      r: [spread(0.5), spread(0.8), spread(0.4)],
      s: 0.75,
      done: true,
    };
  });
  return states;
}

// مكان الكاميرا والنقطة اللي تطالعها في كل حالة
// الكاميرا في الوسط، والمسرح (STAGE) على جنب، فالمشهد يطلع في الجهة الفاضية من الشاشة
const CAMERAS = [
  { p: [0, 0.3, 9.5], look: [0, 0, 0] },
  { p: [0, 0.6, 11.5], look: [0, 0, -1] },
  { p: [0, 2.8, 8.4], look: [0, -0.9, 0] },
  { p: [0, 0, 8.4], look: [0, 0, 0] },
  { p: [0, 0, 9.4], look: [0, 0, 0] },
  { p: [0, 0.2, 8.2], look: [0, 0, 0] },
  { p: [0, 0, 10], look: [0, 0, -1] },
];

function start() {
  if (!canvas || !webglAvailable()) return;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' });
  } catch (err) {
    return; // الصفحة تبقى تشتغل بدون المشهد
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(PAPER, 10, 24);
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 60);

  scene.add(new THREE.HemisphereLight(C.sky, C.ground, C.light));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(-4, 6, 8);
  scene.add(sun);

  /* البطاقات */
  const geometry = new THREE.BoxGeometry(1.6, 1, 0.035);
  const edge = new THREE.MeshStandardMaterial({ color: C.edge, roughness: 0.9 });
  const faces = TAGS.map((color) => [cardTexture(color, false), cardTexture(color, true)]);
  const states = buildStates(COUNT);
  const cards = [];
  for (let i = 0; i < COUNT; i++) {
    const tag = i % TAGS.length;
    const todo = new THREE.MeshStandardMaterial({ map: faces[tag][0], roughness: 0.65 });
    const done = new THREE.MeshStandardMaterial({ map: faces[tag][1], roughness: 0.65, transparent: true, opacity: 0 });
    const mesh = new THREE.Mesh(geometry, [edge, edge, edge, edge, todo, edge]);
    // نسخة «منجزة» فوق نفس البطاقة، تظهر تدريجيًا في فصل الإنجاز
    const doneFace = new THREE.Mesh(new THREE.PlaneGeometry(1.6, 1), done);
    doneFace.position.z = 0.019;
    mesh.add(doneFace);
    mesh.userData = { done, phase: rand() * Math.PI * 2, speed: 0.4 + rand() * 0.5 };
    scene.add(mesh);
    cards.push(mesh);
  }

  /* حلقة المؤقت (فصل التركيز) */
  const focusGroup = new THREE.Group();
  const ringTrack = new THREE.Mesh(
    new THREE.TorusGeometry(2.2, 0.09, 24, 160),
    new THREE.MeshStandardMaterial({ color: C.track, roughness: 0.5 }),
  );
  const ringFill = new THREE.Mesh(
    new THREE.TorusGeometry(2.2, 0.13, 24, 160, Math.PI * 2),
    new THREE.MeshStandardMaterial({ color: FLOW, emissive: FLOW, emissiveIntensity: 0.35, roughness: 0.3 }),
  );
  ringFill.rotation.z = Math.PI / 2;
  const core = new THREE.Mesh(
    new THREE.SphereGeometry(0.55, 48, 48),
    new THREE.MeshStandardMaterial({ color: 0xffe066, emissive: 0xffd43b, emissiveIntensity: 0.55, roughness: 0.35 }),
  );
  focusGroup.add(ringTrack, ringFill, core);
  focusGroup.position.set(STAGE, 0, -0.6);
  focusGroup.userData.base = 0.78; // الحلقة أصغر شوي عشان البطاقات تدور حولها
  scene.add(focusGroup);

  /* شريط الإنجاز (فصل الإنجاز) */
  const barGroup = new THREE.Group();
  const barTrack = new THREE.Mesh(
    new THREE.BoxGeometry(8.2, 0.22, 0.12),
    new THREE.MeshStandardMaterial({ color: C.track, roughness: 0.8 }),
  );
  const barFill = new THREE.Mesh(
    new THREE.BoxGeometry(8.2, 0.24, 0.14),
    new THREE.MeshStandardMaterial({ color: 0xffe066, emissive: 0xffd43b, emissiveIntensity: 0.3, roughness: 0.4 }),
  );
  barFill.geometry.translate(rtl ? -4.1 : 4.1, 0, 0); // يكبر من البداية للنهاية
  barFill.position.x = rtl ? 4.1 : -4.1;
  barGroup.add(barTrack, barFill);
  barGroup.position.set(STAGE, -0.75, 0.3);
  barGroup.userData.base = 0.62;
  scene.add(barGroup);

  /* ورق المربعات في الخلفية */
  const grid = new THREE.GridHelper(60, 60, C.grid1, C.grid2);
  grid.rotation.x = Math.PI / 2;
  grid.position.z = -6;
  scene.add(grid);

  /* التمرير: نحسب «وين احنا في القصة» كرقم عشري من 0 إلى 6 */
  const sections = Array.from(document.querySelectorAll('[data-chapter]'));
  const dots = Array.from(document.querySelectorAll('[data-dot]'));
  const bar = document.getElementById('story-progress');
  let target = 0;
  let current = 0;

  function readScroll() {
    const mid = window.scrollY + window.innerHeight * 0.5;
    let value = 0;
    for (let i = 0; i < sections.length; i++) {
      const top = sections[i].offsetTop;
      const height = sections[i].offsetHeight || 1;
      if (mid >= top) value = i + clamp((mid - top) / height);
    }
    target = clamp(value - 0.5, 0, states.length - 1);
    const max = document.documentElement.scrollHeight - window.innerHeight;
    if (bar) bar.style.transform = `scaleX(${max > 0 ? clamp(window.scrollY / max) : 0})`;
    const active = Math.round(target);
    dots.forEach((dot, i) => dot.classList.toggle('is-on', i === active));
    sections.forEach((s, i) => s.classList.toggle('is-active', i === active));
  }

  /* الماوس: ميلان خفيف للكاميرا */
  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener('pointermove', (e) => {
    pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
    pointer.ty = (e.clientY / window.innerHeight) * 2 - 1;
  }, { passive: true });

  function resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // على الجوال نبعد الكاميرا شوي عشان المشهد يدخل في الشاشة الضيقة
    camera.fov = w < 700 ? 62 : 45;
    camera.updateProjectionMatrix();
  }

  const pos = new THREE.Vector3();
  const look = new THREE.Vector3();
  const tmpA = new THREE.Vector3();
  const tmpB = new THREE.Vector3();
  const narrow = () => window.innerWidth < 900;

  function frame(time) {
    const t = time / 1000;
    // نلحق التمرير بنعومة (أو مباشرة لمن يفضّل تقليل الحركة)
    current = reduceMotion ? target : lerp(current, target, 0.075);
    const i = Math.min(Math.floor(current), states.length - 2);
    const f = smooth(clamp((current - i - 0.12) / 0.76)); // ثبات بسيط عند كل فصل
    const from = states[i];
    const to = states[i + 1];
    const idle = reduceMotion ? 0 : 1;
    const centre = narrow() ? 0 : 1; // على الشاشات الضيقة المشهد في الوسط خلف النص

    cards.forEach((card, k) => {
      const a = from[k];
      const b = to[k];
      const { phase, speed, done } = card.userData;
      tmpA.fromArray(a.p);
      tmpB.fromArray(b.p);
      card.position.lerpVectors(tmpA, tmpB, f);
      // طفو خفيف مستمر
      card.position.y += Math.sin(t * speed + phase) * 0.06 * idle;
      card.rotation.set(
        lerp(a.r[0], b.r[0], f) + Math.sin(t * speed * 0.7 + phase) * 0.04 * idle,
        lerp(a.r[1], b.r[1], f) + Math.cos(t * speed * 0.6 + phase) * 0.05 * idle,
        lerp(a.r[2], b.r[2], f),
      );
      // في فصل التركيز البطاقات تدور حول الحلقة
      const orbit = (a.orbit ? 1 - f : 0) + (b.orbit ? f : 0);
      if (orbit > 0 && idle) {
        const spin = t * 0.15 * orbit;
        const cx = focusGroup.position.x;
        const dx = card.position.x - cx;
        const dy = card.position.y;
        card.position.x = cx + dx * Math.cos(spin) - dy * Math.sin(spin);
        card.position.y = dx * Math.sin(spin) + dy * Math.cos(spin);
        card.rotation.z += spin;
      }
      card.scale.setScalar(lerp(a.s, b.s, f));
      done.opacity = lerp(a.done ? 1 : 0, b.done ? 1 : 0, f);
    });

    // الحلقة تظهر في فصل التركيز (4) فقط
    const focusAmount = clamp(1 - Math.abs(current - 4) * 1.4);
    focusGroup.scale.setScalar(0.001 + focusAmount * focusGroup.userData.base);
    focusGroup.rotation.y = Math.sin(t * 0.4) * 0.25 * idle;
    // نعيد بناء القوس فقط إذا تغيّر طوله (120 خطوة)، مو كل إطار
    const arcStep = Math.round(clamp(0.12 + (current - 3.4) * 0.9, 0.01, 1) * 120);
    if (arcStep !== ringFill.userData.step) {
      ringFill.userData.step = arcStep;
      ringFill.geometry.dispose();
      ringFill.geometry = new THREE.TorusGeometry(2.2, 0.13, 20, 120, (Math.PI * 2 * arcStep) / 120);
    }
    core.scale.setScalar(1 + Math.sin(t * 2.2) * 0.06 * idle);

    // شريط الإنجاز يظهر ويتعبى في فصل الإنجاز (5)
    const barAmount = clamp(1 - Math.abs(current - 5) * 1.6);
    barGroup.scale.set(barGroup.userData.base, barAmount, barAmount);
    barGroup.visible = barAmount > 0.01;
    barFill.scale.x = clamp((current - 4.4) / 0.9, 0.001, 1);

    // الكاميرا
    const ca = CAMERAS[i];
    const cb = CAMERAS[i + 1];
    pos.fromArray(ca.p).lerp(tmpA.fromArray(cb.p), f);
    look.fromArray(ca.look).lerp(tmpB.fromArray(cb.look), f);
    if (!centre) {
      // الشاشة الضيقة (جوال): الكاميرا تطالع المسرح نفسه وتبعد شوي، والنص تحت
      const k = clamp(1 - Math.abs(current - 6)); // في النهاية نرجع للوسط
      pos.x += STAGE * (1 - k);
      look.x += STAGE * (1 - k);
      pos.z += 3.8;
      look.y -= 1.3 * (1 - k);
      pos.y -= 1.3 * (1 - k);
    }
    pointer.x = lerp(pointer.x, pointer.tx, 0.05);
    pointer.y = lerp(pointer.y, pointer.ty, 0.05);
    camera.position.set(pos.x + pointer.x * 0.5 * idle, pos.y - pointer.y * 0.35 * idle, pos.z);
    camera.lookAt(look);

    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }

  resize();
  readScroll();
  current = target;
  window.addEventListener('resize', () => { resize(); readScroll(); });
  window.addEventListener('scroll', readScroll, { passive: true });
  requestAnimationFrame(frame);
  document.documentElement.classList.add('has-scene');
}

start();
