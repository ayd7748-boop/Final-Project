"""
cf_smtp.py — إرسال الإيميل من Cloudflare Workers إلى Gmail.

مكتبة smtplib ما تشتغل في Cloudflare (ما فيه sockets عادية)، بس Cloudflare يعطينا connect()
من "cloudflare:sockets" لفتح اتصال TCP مشفّر. فهنا نكلّم Gmail بنفس لغة SMTP خطوة خطوة:

    السيرفر: 220 جاهز
    نحن: EHLO          ← السيرفر: 250
    نحن: AUTH PLAIN    ← السيرفر: 235 (دخول صحيح) أو 535 (كلمة مرور غلط)
    نحن: MAIL FROM     ← 250
    نحن: RCPT TO       ← 250
    نحن: DATA          ← 354، ثم نرسل الرسالة وننهيها بـ "."  ← 250
    نحن: QUIT

الدالة send لها نفس شكل mailer.smtp_send، فـ worker.py يحطها مكان mailer.SEND.
"""
import base64
import smtplib
from email import policy

from js import Object, Uint8Array
from pyodide.ffi import run_sync, to_js
from workers import import_from_javascript

HOST = "smtp.gmail.com"
PORT = 465            # SMTP مشفّر من البداية (Cloudflare يمنع المنفذ 25 بس)


def _js(obj):
    """قاموس Python -> كائن JavaScript."""
    return to_js(obj, dict_converter=Object.fromEntries)


class Connection:
    """اتصال SMTP واحد فوق socket حق Cloudflare."""

    def __init__(self, host, port):
        """يفتح الاتصال المشفّر (TLS) مع السيرفر."""
        sockets = import_from_javascript("cloudflare:sockets")
        self.socket = sockets.connect(_js({"hostname": host, "port": port}), _js({"secureTransport": "on"}))
        self.reader = self.socket.readable.getReader()
        self.writer = self.socket.writable.getWriter()
        self.buffer = b""

    def write(self, data):
        """يرسل bytes للسيرفر."""
        array = Uint8Array.new(len(data))
        array.assign(data)
        run_sync(self.writer.write(array))

    def reply(self):
        """يقرا رد السيرفر كامل (ممكن يكون أكثر من سطر). يرجع (الرقم، النص)."""
        lines = []
        while True:
            while b"\r\n" not in self.buffer:
                chunk = run_sync(self.reader.read())
                if chunk.done:
                    raise smtplib.SMTPServerDisconnected("السيرفر قفل الاتصال")
                self.buffer += chunk.value.to_bytes()
            line, self.buffer = self.buffer.split(b"\r\n", 1)
            lines.append(line)
            if len(line) < 4 or line[3:4] != b"-":     # "250-..." يعني فيه أسطر بعدها
                break
        try:
            code = int(lines[-1][:3])
        except ValueError:
            raise smtplib.SMTPResponseException(-1, b"\n".join(lines))
        return code, b"\n".join(lines)

    def command(self, text, expected):
        """يرسل أمر SMTP ويتأكد إن الرد من الأرقام المتوقعة، وإلا يرفع خطأ smtplib المناسب."""
        self.write(text.encode("utf-8") + b"\r\n")
        code, msg = self.reply()
        if code not in expected:
            if code == 535:
                raise smtplib.SMTPAuthenticationError(code, msg)
            raise smtplib.SMTPResponseException(code, msg)
        return code

    def close(self):
        """يقفل الاتصال (ولو صار خطأ ما يهمنا)."""
        try:
            self.socket.close()
        except Exception:
            pass


def dot_stuff(data):
    """في SMTP، السطر اللي يبدأ بنقطة لازم تنضاف له نقطة ثانية (لأن "." لحالها تعني نهاية الرسالة)."""
    lines = data.split(b"\r\n")
    return b"\r\n".join(b"." + line if line.startswith(b".") else line for line in lines)


def send(sender, password, recipient, email):
    """يرسل email (EmailMessage) من sender إلى recipient عن طريق Gmail. يرفع خطأ smtplib إذا فشل."""
    connection = Connection(HOST, PORT)
    try:
        code, _msg = connection.reply()
        if code != 220:
            raise smtplib.SMTPConnectError(code, _msg)
        connection.command("EHLO studyflow", {250})
        token = base64.b64encode(f"\0{sender}\0{password}".encode("utf-8")).decode("ascii")
        connection.command(f"AUTH PLAIN {token}", {235})
        connection.command(f"MAIL FROM:<{sender}>", {250})
        connection.command(f"RCPT TO:<{recipient}>", {250, 251})
        connection.command("DATA", {354})
        body = dot_stuff(email.as_bytes(policy=policy.SMTP))
        if not body.endswith(b"\r\n"):
            body += b"\r\n"
        connection.write(body + b".\r\n")
        code, msg = connection.reply()
        if code != 250:
            raise smtplib.SMTPDataError(code, msg)
        try:
            connection.command("QUIT", {221})
        except Exception:
            pass                                   # الرسالة انرسلت أصلًا
    finally:
        connection.close()
