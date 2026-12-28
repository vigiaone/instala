"""verify.py [refused]: does the stack work, as a browser and as the apps see it? Runs inside the
stack's network, where the public names lead to Caddy. Changes nothing.

  every panel   answers /healthz over https, and its sign-in leads to the login page
  every module  has a token the central panel accepts

With "refused", prints only whose token is refused, modules and valida's scanner (for ./vigia connect).
"""
import json, os, ssl, sys, time, urllib.error, urllib.parse, urllib.request

from common import conf, path, read_env

C = conf()
S = read_env("state/secrets.env")
ctx = ssl.create_default_context()
for f in sorted(os.listdir(path("state/ca"))):
    ctx.load_verify_locations(path("state/ca", f))


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


web = urllib.request.build_opener(Stay, urllib.request.HTTPSHandler(context=ctx))


def ask(url, data=None, headers=None):
    try:
        with web.open(urllib.request.Request(url, data=data, headers=headers or {}), timeout=10) as r:
            return r.status, r.headers, r.read(4096)
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read(4096)
    except (urllib.error.URLError, OSError) as e:
        return 0, {}, str(getattr(e, "reason", e)).encode()


def why(r):
    return f"http {r[0]}" if r[0] else r[2].decode(errors="replace")[:120]


def health(host, where="/healthz"):
    r = ask(f"https://{host}{where}")
    return "" if r[0] == 200 else why(r)


def sign_in(host):
    """/login goes to Zitadel, and Zitadel, that knows this app and its address, to its login page."""
    r = ask(f"https://{host}/login")
    for _ in range(4):
        to = r[1].get("Location", "") if r[0] in (302, 303, 307) else ""
        if not to:
            return "the sign-in stopped at " + why(r)
        u = urllib.parse.urlsplit(to)
        if u.netloc == C["login"] and u.path.startswith("/ui/v2/login/login") and "authRequest=" in to:
            return ""
        if u.netloc and u.netloc not in (C["login"], host):
            return "the sign-in leads to " + u.netloc
        r = ask(to if u.netloc else f"https://{host}{to}")
    return "the sign-in goes in circles"


def token(m):
    t = S.get(f"{m.upper()}_CENTRAL_TOKEN", "")
    if not t:
        return "no token"
    # an empty body: 400 means the token was accepted (the batch is read after it), nothing is stored
    r = ask(f"https://{C['vigia']}/api/ingest/v1/{m}", b"{}", {"Authorization": "Bearer " + t, "Content-Type": "application/json"})
    return "" if r[0] == 400 else ("refused" if r[0] in (401, 403) else why(r))


def scanner():
    """valida's scanner takes its work from the panel with a token of its own. No round is 0."""
    t = S.get("VALIDA_SCANNER_TOKEN", "")
    if not t:
        return "no token"
    r = ask(f"https://valida.{C['DOMAIN']}/api/v1/scanner/rounds/0/heartbeat", b"{}", {"Authorization": "Bearer " + t, "Content-Type": "application/json"})
    return "refused" if r[0] in (401, 403) else ("" if 400 <= r[0] < 500 else why(r))


tokens = [(m, "reports to the central panel", lambda m=m: token(m)) for m in C["modules"]]
if "valida" in C["modules"]:
    tokens.append(("valida-scanner", "takes work from valida", scanner))
if sys.argv[1:] == ["refused"]:
    print("\n".join(who for who, _, f in tokens if f() in ("refused", "no token")))
    sys.exit()

checks = [(C["login"], "answers", lambda: health(C["login"], "/debug/healthz") and health(C["login"], "/.well-known/openid-configuration"))]
for h in [C["vigia"]] + [f"{m}.{C['DOMAIN']}" for m in C["modules"]]:
    checks += [(h, "answers", lambda h=h: health(h)), (h, "sign-in", lambda h=h: sign_in(h))]
checks += tokens
bad = 0
until = time.time() + float(os.environ.get("VERIFY_WAIT", "0"))   # a certificate takes a while the first time
for host, what, f in checks:
    err = f()
    while err and time.time() < until:
        time.sleep(3)
        err = f()
    bad += bool(err)
    print(f"  {'FAIL' if err else 'ok  '} {host:<34} {what}{': ' + err if err else ''}", flush=True)
sys.exit(1 if bad else 0)
