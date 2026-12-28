"""central.py: what the stack needs at the sign-in (Zitadel), made if missing. Safe to run again.
The setup token comes on stdin; the new secrets go to state/secrets.env, the ids (no secret) to
state/central.json.

  - lockout, how long a sign-in is reused, the login's "E-mail" label, SMTP (a changed one is made new: Zitadel 4.22 breaks an
    SMTP it updates)
  - project "vigia" with the roles owner, admin, editor, viewer
  - one OIDC app for the central panel and one for each module, roles in the ID token
  - your organization, with a grant of the project, and the first administrator as its owner
  - the organization "people" and the machine user "vigia-invites", with only what invitations need
"""
import datetime, hashlib, json, os, sys, time, urllib.error, urllib.request

from common import conf, die, path, read_env, write, write_env

C = conf()
TOKEN = sys.stdin.readline().strip()
if not TOKEN:
    die("no setup token on stdin")
ROLES = ["owner", "admin", "editor", "viewer"]
EQ = "TEXT_QUERY_METHOD_EQUALS"
LIFETIMES = ["passwordCheckLifetime", "externalLoginCheckLifetime", "secondFactorCheckLifetime", "multiFactorCheckLifetime"]


def call(method, where, body=None, org=None):
    data = None if method == "GET" else json.dumps(body or {}).encode()
    req = urllib.request.Request("http://zitadel:8080" + where, method=method, data=data)
    for k, v in (("Authorization", "Bearer " + TOKEN), ("Content-Type", "application/json"), ("Host", C["login"]),
                 ("X-Forwarded-Proto", "https"), *((("x-zitadel-orgid", org),) if org else ())):
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read()).get("message", "")
        except ValueError:
            why = ""
        die(f"Zitadel, {method} {where}: {e.code} {why[:200]}")   # never the body sent: it may hold a secret


def first(res):
    return (res.get("result") or [None])[0]


def soon(search):
    """The first result of a search for what is known to exist: Zitadel lists it a moment after making
    it. For what we make ourselves, use the id the creation returns."""
    for _ in range(20):
        if found := first(search()):
            return found
        time.sleep(1)


def say(msg):
    print("  " + msg, flush=True)


secrets = read_env("state/secrets.env")


def keep(k, v):
    secrets[k] = v
    write_env("state/secrets.env", secrets)   # at once: Zitadel shows a secret only when it makes it


# instance settings
lock = call("GET", "/admin/v1/policies/lockout")["policy"]
if (lock.get("maxPasswordAttempts"), lock.get("maxOtpAttempts")) != ("10", "10"):
    call("PUT", "/admin/v1/policies/password/lockout", {"maxPasswordAttempts": "10", "maxOtpAttempts": "10"})
    say("lockout after 10 wrong passwords or codes")
if not os.path.exists(path("state/done/lifetimes")):   # once: the person may change it in the console
    p = call("GET", "/admin/v1/policies/login")["policy"]
    body = {k: v for k, v in p.items() if k not in ("details", "isDefault", "idps")}
    if any(p.get(k) != "7200s" for k in LIFETIMES):
        call("PUT", "/admin/v1/policies/login", {**body, **{k: "7200s" for k in LIFETIMES}})
        say("a sign-in holds for 2 hours across the panels")
    write("state/done/lifetimes", "")
if not os.path.exists(path("state/done/labels")):   # the login asks for a "loginname"; here it is the e-mail
    where = "/v2/settings/hosted_login_translation"
    for lang, (label, text) in {"en": ("Email", "Enter your account's email."), "pt": ("E-mail", "Entre com o e-mail da sua conta.")}.items():
        own = call("GET", f"{where}?instance=true&locale={lang}&ignoreInheritance=true").get("translations") or {}
        page = own.setdefault("loginname", {})
        page["description"] = text
        page.setdefault("labels", {}).update({k: label for k in ("loginname", "username", "usernameOrEmail")})
        call("PUT", where, {"instance": True, "locale": lang, "translations": own})
    write("state/done/labels", "")
if C["SMTP_HOST"]:
    pw = ""
    if C["SMTP_USER"]:
        pw = secrets.get("SMTP_PASSWORD", "")
        if not pw:
            die("SMTP_USER is set and there is no password: ./vigia smtp-password")
    want = {"senderAddress": C["SMTP_FROM"], "senderName": "vigia", "tls": True, "host": f"{C['SMTP_HOST']}:{C['SMTP_PORT']}",
            "user": C["SMTP_USER"]}
    mark = "vigia " + hashlib.sha256(json.dumps([want, secrets["ZITADEL_MASTERKEY"], pw]).encode()).hexdigest()[:16]
    old = call("POST", "/admin/v1/smtp/_search").get("result", [])
    if not any(o.get("state") == "SMTP_CONFIG_ACTIVE" and o.get("description") == mark for o in old):
        new = call("POST", "/admin/v1/smtp", {**want, "password": pw, "description": mark})["id"]
        call("POST", f"/admin/v1/smtp/{new}/_activate")
        for o in old:
            if o.get("description", "").startswith("vigia "):   # only those this script made
                call("DELETE", f"/admin/v1/smtp/{o['id']}")
        say("mail through " + want["host"])

# project and roles
proj = first(call("POST", "/management/v1/projects/_search", {"queries": [{"nameQuery": {"name": "vigia", "method": EQ}}]}))
pid = proj["id"] if proj else call("POST", "/management/v1/projects", {"name": "vigia", "projectRoleAssertion": True})["id"]
have = {r["key"] for r in call("POST", f"/management/v1/projects/{pid}/roles/_search").get("result", [])}
if set(ROLES) - have:
    call("POST", f"/management/v1/projects/{pid}/roles/_bulk", {"roles": [{"key": k, "displayName": k} for k in ROLES if k not in have]})
    say("project vigia and its roles")


def oidc_app(host, id_key, secret_key):
    """Returns the client id; the secret is kept when made, and made again only if we lost it."""
    a = first(call("POST", f"/management/v1/projects/{pid}/apps/_search", {"queries": [{"nameQuery": {"name": host, "method": EQ}}]}))
    if a:
        cid = a["oidcConfig"]["clientId"]
        if not secrets.get(secret_key):
            keep(secret_key, call("POST", f"/management/v1/projects/{pid}/apps/{a['id']}/oidc_config/_generate_client_secret")["clientSecret"])
    else:
        made = call("POST", f"/management/v1/projects/{pid}/apps/oidc", {
            "name": host, "redirectUris": [f"https://{host}/auth/callback"], "postLogoutRedirectUris": [f"https://{host}/"],
            "responseTypes": ["OIDC_RESPONSE_TYPE_CODE"], "grantTypes": ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"],
            "appType": "OIDC_APP_TYPE_WEB", "authMethodType": "OIDC_AUTH_METHOD_TYPE_BASIC", "devMode": False,
            "idTokenRoleAssertion": True, "idTokenUserinfoAssertion": True, "accessTokenType": "OIDC_TOKEN_TYPE_BEARER"})
        cid = made["clientId"]
        keep(secret_key, made["clientSecret"])
        say("sign-in for " + host)
    keep(id_key, cid)
    return cid


client_id = oidc_app(C["vigia"], "CENTRALIZA_CLIENT_ID", "CENTRALIZA_CLIENT_SECRET")
for m in C["modules"]:
    oidc_app(f"{m}.{C['DOMAIN']}", f"{m.upper()}_LOGIN_CLIENT_ID", f"{m.upper()}_LOGIN_CLIENT_SECRET")


def org_named(name):
    o = first(call("POST", "/admin/v1/orgs/_search", {"queries": [{"nameQuery": {"name": name, "method": EQ}}]}))
    if o:
        return o["id"]
    say("organization " + name)
    return call("POST", "/management/v1/orgs", {"name": name})["id"]


org = org_named(C["ORG_SLUG"])
grants = [g["grantId"] for g in call("POST", f"/management/v1/projects/{pid}/grants/_search").get("result", []) if g.get("grantedOrgId") == org]
grant = grants[0] if grants else call("POST", f"/management/v1/projects/{pid}/grants", {"grantedOrgId": org, "roleKeys": ROLES})["grantId"]

admin = soon(lambda: call("POST", "/management/v1/users/_search", {"queries": [{"emailQuery": {"emailAddress": C["ADMIN_EMAIL"], "method": EQ}}]}))
if not admin:
    die(f"no user {C['ADMIN_EMAIL']} at the sign-in")
admin_org = admin["details"]["resourceOwner"]
if not call("POST", "/management/v1/users/grants/_search", {"queries": [{"userIdQuery": {"userId": admin["id"]}}, {"projectIdQuery": {"projectId": pid}}]}, org=org).get("result"):
    call("POST", f"/management/v1/users/{admin['id']}/grants", {"projectId": pid, "projectGrantId": grant, "roleKeys": ["owner"]}, org=org)
    say(f"{C['ADMIN_EMAIL']} is owner of {C['ORG_SLUG']}")

# invitations
people = org_named("people")
u = first(call("POST", "/management/v1/users/_search", {"queries": [{"userNameQuery": {"userName": "vigia-invites", "method": EQ}}]}))
uid = u["id"] if u else call("POST", "/management/v1/users/machine", {
    "userName": "vigia-invites", "name": "vigia invitations", "accessTokenType": "ACCESS_TOKEN_TYPE_BEARER"})["userId"]
for where, role, o in (("/admin/v1/members", "IAM_OWNER_VIEWER", None), ("/management/v1/orgs/me/members", "ORG_USER_MANAGER", people),
                       ("/management/v1/orgs/me/members", "ORG_USER_PERMISSION_EDITOR", org)):
    if not call("POST", where + "/_search", {"queries": [{"userIdQuery": {"userId": uid}}]}, org=o).get("result"):
        call("POST", where, {"userId": uid, "roles": [role]}, org=o)
if not secrets.get("INVITES_CENTRAL_TOKEN"):
    exp = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3650)
    keep("INVITES_CENTRAL_TOKEN", call("POST", f"/management/v1/users/{uid}/pats", {"expirationDate": exp.strftime("%Y-%m-%dT%H:%M:%SZ")})["token"])
    say("the invitations' account")

write("state/central.json", json.dumps({"project": pid, "client_id": client_id, "org": org, "people": people,
                                        "admin": admin["id"], "admin_org": admin_org}, indent=1) + "\n")
