"""check.py: vigia.conf, DNS and mail, before anything is installed. Changes nothing, sends no mail."""
import smtplib, socket, ssl, sys

from common import conf, read_env

C = conf()
bad = 0


def line(level, what, msg):
    global bad
    bad += level == "FAIL"
    print(f"  {level} {what:<34} {msg}")


line("ok  ", "vigia.conf", "modules: " + (" ".join(C["modules"]) or "none"))
seen = {}
for h in [C["vigia"], C["login"]] + [f"{m}.{C['DOMAIN']}" for m in C["modules"]]:
    try:
        seen[h] = sorted({a[4][0] for a in socket.getaddrinfo(h, 443, type=socket.SOCK_STREAM)})
        line("ok  ", h, " ".join(seen[h]))
    except OSError:
        line("FAIL" if C["TLS"] == "acme" else "warn", h, "no DNS record")
if len({tuple(a) for a in seen.values()}) > 1:
    line("warn", "DNS", "the names lead to different addresses")
if seen:
    print("       (compare with this machine's public address: a name that leads elsewhere gets no certificate)")
if not C["SMTP_HOST"]:
    line("warn", "mail", "no SMTP_HOST: no invitations nor password resets by mail")
else:
    where = f"{C['SMTP_HOST']}:{C['SMTP_PORT']}"
    pw = read_env("state/secrets.env").get("SMTP_PASSWORD", "")
    try:
        with smtplib.SMTP(C["SMTP_HOST"], int(C["SMTP_PORT"]), timeout=10) as s:
            s.starttls(context=ssl.create_default_context())
            s.ehlo()
            if C["SMTP_USER"] and pw:
                s.login(C["SMTP_USER"], pw)
                line("ok  ", "mail", where + " accepts the account")
            elif C["SMTP_USER"]:
                line("FAIL", "mail", where + " answers; the password is missing: ./vigia smtp-password")
            else:
                line("ok  ", "mail", where + " answers")
    except (OSError, smtplib.SMTPException) as e:
        line("FAIL", "mail", f"{where}: {type(e).__name__}")
sys.exit(1 if bad else 0)
