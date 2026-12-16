"""
build.py — يجهز ملفات Cloudflare من نفس كود المشروع (ما نكرر الكود).

التشغيل من داخل مجلد cloudflare:
    python build.py
    uv run pywrangler deploy

وش يسوي:
  - ينسخ ملفات Python إلى cloudflare/src/
  - يحوّل كل ملفات templates/ إلى قاموس في src/cf_templates.py (Cloudflare ما يقرأ مجلدات)
  - يحوّل ملفات static/ (CSS و JavaScript والصور) إلى src/cf_static.py، وworker.py يخدمها بنفسه
"""
import base64
import mimetypes
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY_FILES = ["app.py", "assistant.py", "storage.py", "i18n.py", "translations_en.py", "mailer.py", "passwords.py", "push.py"]
SKIP_STATIC = {"img/logo-512.png", "img/team/README.txt"}   # ملفات ما يستخدمها الموقع


def build():
    """يبني مجلد src ويرجع (عدد القوالب، عدد الملفات الثابتة)."""
    src = os.path.join(HERE, "src")
    shutil.rmtree(src, ignore_errors=True)
    shutil.rmtree(os.path.join(HERE, "public"), ignore_errors=True)   # من نسخة قديمة
    os.makedirs(src)
    for name in PY_FILES:
        shutil.copy(os.path.join(ROOT, name), src)
    shutil.copy(os.path.join(HERE, "worker.py"), src)
    shutil.copy(os.path.join(HERE, "cf_smtp.py"), src)

    templates = {}
    folder = os.path.join(ROOT, "templates")
    for name in sorted(os.listdir(folder)):
        if name.endswith(".html"):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                templates[name] = f.read()
    with open(os.path.join(src, "cf_templates.py"), "w", encoding="utf-8") as f:
        f.write('"""ملف مولّد تلقائيًا من build.py: كل القوالب كنصوص. لا تعدله، عدّل templates/ بداله."""\n')
        f.write(f"TEMPLATES = {templates!r}\n")

    static = {}
    folder = os.path.join(ROOT, "static")
    for base, _dirs, names in os.walk(folder):
        for name in names:
            path = os.path.relpath(os.path.join(base, name), folder).replace(os.sep, "/")
            if path in SKIP_STATIC:
                continue
            kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if kind.startswith("text/") or name.endswith((".js", ".svg")):
                kind += "; charset=utf-8"
            with open(os.path.join(base, name), "rb") as f:
                static[path] = (kind, base64.b64encode(f.read()).decode("ascii"))
    with open(os.path.join(src, "cf_static.py"), "w", encoding="utf-8") as f:
        f.write('"""ملف مولّد تلقائيًا من build.py: ملفات static بصيغة base64. لا تعدله، عدّل static/ بداله."""\n')
        f.write(f"STATIC = {static!r}\n")
    return len(templates), len(static)


if __name__ == "__main__":
    pages, files = build()
    print(f"تم التجهيز: {pages} قالب و {files} ملف ثابت")
