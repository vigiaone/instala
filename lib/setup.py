"""setup.py: everything `./vigia` writes on this machine, from vigia.conf.

  prepare    state/compose.env, the secrets (made once, kept) and each service's env file
  settings   config/<app>/*.yaml, from vigia.conf and state/central.json (what central.py made)
  sql        prints the SQL that makes each app's role and database (idempotent)
"""
import hashlib, json, os, secrets, sys

from common import MODULES, MORE, conf, die, fixed, generated, path, read_env, write, write_env

DATABASES = ["zitadel", "centraliza"] + MODULES


def make_secrets():
    s = read_env("state/secrets.env")
    new = lambda k, v: s.setdefault(k, v)
    new("POSTGRES_PASSWORD", secrets.token_hex(24))
    for d in DATABASES:
        new(f"DB_{d.upper()}", secrets.token_hex(24))
    new("ZITADEL_MASTERKEY", secrets.token_hex(16))   # exactly 32 characters
    new("LOGIN_COOKIE", secrets.token_hex(24))
    new("ADMIN_PASSWORD", "Vg-" + secrets.token_urlsafe(18) + "7!")
    new("INVITES_TOKEN", secrets.token_hex(32))
    new("CENTRALIZA_SECRET", secrets.token_hex(32))
    for m in MODULES:
        new(f"{m.upper()}_SECRET", secrets.token_hex(32))
        new(f"{m.upper()}_AUTH_KEY", secrets.token_hex(32))
    new("RASTREIA_WORKER_KEY", secrets.token_hex(32))
    new("ATUALIZA_WORKER_KEY", secrets.token_hex(32))
    write_env("state/secrets.env", s)
    return s


def digest(files):
    h = hashlib.sha256()
    for f in files:
        h.update(b"\0" + (open(f, "rb").read() if os.path.exists(f) else b""))
    return h.hexdigest()[:16]


def prepare():
    c = conf()
    fixed(c)
    os.umask(0o077)
    for d in ("state/env", "state/done"):
        os.makedirs(path(d), exist_ok=True)
    for d in ("state/ca", "state/caddy", "config/centraliza", "config/atualiza-ssh", *(f"config/{m}" for m in MODULES)):
        os.makedirs(path(d), exist_ok=True)
        os.chmod(path(d), 0o755)   # read by the containers' own users; state/ above them is 0700
    os.chmod(path("state"), 0o700)
    os.chmod(path("Caddyfile"), 0o644)   # Caddy reads it as another user, whatever the umask of the clone
    if not os.path.exists(path("state/versions")):
        write("state/versions", open(path("versions")).read())
    # what this installation runs; an image it never had (a new module's) comes from the new file
    versions = {**read_env("versions"), **read_env("state/versions")}
    if versions != read_env("state/versions"):
        write("state/versions", "".join(f"{k}={v}\n" for k, v in versions.items()))
    names = (c["ADMIN_NAME"].split(None, 1) + ["-"])[:2]
    profiles = ",".join(c["modules"])
    write_env("state/compose.env", {
        "DOMAIN": c["DOMAIN"], "VIGIA_HOST": c["vigia"], "LOGIN_HOST": c["login"], "ADMIN_EMAIL": c["ADMIN_EMAIL"],
        "ADMIN_FIRST": names[0], "ADMIN_LAST": names[1], "ORG_SLUG": c["ORG_SLUG"], "LANGUAGE": c["LANGUAGE"],
        "TLS": c["TLS"], "CADDY_GLOBAL": "local_certs" if c["TLS"] == "internal" else "",
        "BIND_ADDRESS": c["BIND_ADDRESS"], "SUBNET": c["SUBNET"], "POSTGRES_PORT": c["POSTGRES_PORT"],
        "COMPOSE_PROFILES": profiles, **versions})
    s = make_secrets()
    for m in MODULES:
        p = path(f"state/caddy/{m}.caddy")
        if m in c["modules"]:
            write(f"state/caddy/{m}.caddy", f"{m}.{c['DOMAIN']} {{\n\timport common\n\treverse_proxy {m}:8080\n}}\n", 0o644)
        elif os.path.exists(p):
            os.remove(p)

    # read again: the settings' hash, so that a change restarts who reads them
    env = read_env("state/compose.env")
    for d in ["centraliza"] + MODULES:
        env[f"HASH_{d.upper()}"] = digest([path(f"config/{d}/{d}.yaml"), path(f"config/{d}/auth.yaml")])
    env["HASH_CADDY"] = digest([path("Caddyfile")] + [path(f"state/caddy/{m}.caddy") for m in MODULES])
    write_env("state/compose.env", env)

    dsn = lambda d: f"postgres://{d}:{s['DB_' + d.upper()]}@postgres:5432/{d}?sslmode=disable"
    e = lambda name, v: write_env(f"state/env/{name}.env", v)
    # what central.py and connect add later is empty until then
    got = lambda k: s.get(k, "")
    e("postgres", {"POSTGRES_PASSWORD": s["POSTGRES_PASSWORD"]})
    e("zitadel", {"ZITADEL_MASTERKEY": s["ZITADEL_MASTERKEY"], "ZITADEL_DATABASE_POSTGRES_DSN": dsn("zitadel"),
                  "ZITADEL_FIRSTINSTANCE_ORG_HUMAN_PASSWORD": s["ADMIN_PASSWORD"]})
    e("login", {"ZITADEL_SESSION_COOKIE_SECRET": s["LOGIN_COOKIE"]})
    e("centraliza", {"CENTRALIZA_DB": dsn("centraliza"), "CENTRALIZA_SECRET": s["CENTRALIZA_SECRET"],
                     "CENTRALIZA_CLIENT_SECRET": got("CENTRALIZA_CLIENT_SECRET"), "CENTRALIZA_INVITES_TOKEN": s["INVITES_TOKEN"]})
    e("invites", {"CENTRALIZA_INVITES_TOKEN": s["INVITES_TOKEN"],
                  "CENTRALIZA_INVITES_CENTRAL_TOKEN": got("INVITES_CENTRAL_TOKEN")})
    for m in MODULES:
        M = m.upper()
        panel = {f"{M}_DB": dsn(m), f"{M}_SECRET": s[f"{M}_SECRET"], f"{M}_LOGIN_CLIENT_ID": got(f"{M}_LOGIN_CLIENT_ID"),
                 f"{M}_LOGIN_CLIENT_SECRET": got(f"{M}_LOGIN_CLIENT_SECRET")}
        if m != "registra":   # it has no local accounts
            panel[f"{M}_AUTH_KEY"] = s[f"{M}_AUTH_KEY"]
        else:
            panel["VIGIA_CENTRAL_TOKEN"] = got("REGISTRA_CENTRAL_TOKEN")
        e(m, panel)
    for m in ("rastreia", "atualiza"):
        M = m.upper()
        e(f"{m}-worker", {f"{M}_DB": dsn(m), f"{M}_WORKER_KEY": s[f"{M}_WORKER_KEY"], "VIGIA_CENTRAL_TOKEN": got(f"{M}_CENTRAL_TOKEN")})
        extra(f"{m}-worker")
    extra("registra")
    for m in MORE:
        M = m.upper()
        e(f"{m}-worker", {f"{M}_DB": dsn(m), "VIGIA_CENTRAL_TOKEN": got(f"{M}_CENTRAL_TOKEN")})
        extra(f"{m}-worker")
    e("valida-scanner", {"VALIDA_SCANNER_TOKEN": got("VALIDA_SCANNER_TOKEN")})   # nothing else: it talks to strangers


def extra(name):
    """The person's own secrets for a service (a bot's token, an API key): config/<name>.env, added
    to what we write, never replacing it."""
    mine = read_env(f"config/{name}.env")
    if not mine:
        return
    now = read_env(f"state/env/{name}.env")
    both = sorted(set(mine) & set(now))
    if both:
        die(f"config/{name}.env: {', '.join(both)} is made by the installer")
    write_env(f"state/env/{name}.env", {**now, **mine})


def sql():
    s = read_env("state/secrets.env")
    for d in DATABASES:
        pw = s["DB_" + d.upper()]
        if not pw.isalnum():
            die("a database password with symbols")
        print(f"""SELECT 'CREATE ROLE {d} LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{d}') \\gexec
ALTER ROLE {d} PASSWORD '{pw}';
SELECT 'CREATE DATABASE {d} OWNER {d}' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname='{d}') \\gexec
REVOKE CONNECT ON DATABASE {d} FROM PUBLIC;""")


HEAD = """# Written by ./vigia up from vigia.conf. It is yours to edit: once you change it, the installer
# leaves it alone. After a change: ./vigia restart {app}
# Every key: https://gitlab.gutocarvalho.net/open/vigia/{app}/-/blob/main/config.example.yaml
"""


def settings():
    c = conf()
    if not os.path.exists(path("state/central.json")):
        die("no state/central.json: run ./vigia up")
    z = json.loads(open(path("state/central.json")).read())
    url = lambda m: f"https://{m}.{c['DOMAIN']}"
    vigia, login = "https://" + c["vigia"], "https://" + c["login"]
    claim = f"urn:zitadel:iam:org:project:{z['project']}:roles"
    generated("config/centraliza/centraliza.yaml", HEAD.format(app="centraliza") + f"""base_url: {vigia}
lang: {c['LANGUAGE']}
trusted_proxies: ["{c['SUBNET']}"]
invites:
  url: http://invites:8080
sign_in:
  type: oidc
  client_id: "{z['client_id']}"
  global_admins: ["oidc:{z['admin']}"]
  oidc:
    issuer: {login}
    scopes: [openid, profile, email]
    org_roles_claim: "{claim}"
    end_session: true
    prompt: login
invites_service:
  central_url: http://zitadel:8080
  central_host: {c['login']}
  project: "{z['project']}"
  people_org: "{z['people']}"
  admin_org: "{z['admin_org']}"
  login_url: {login}
  global_admins: ["{z['admin']}"]
""")

    def auth(m):
        return f"""auth:
  providers:
    - id: vigia
      type: oidc
      label: Vigia
      issuer: {login}
      client_id_env: {m.upper()}_LOGIN_CLIENT_ID
      client_secret_env: {m.upper()}_LOGIN_CLIENT_SECRET
      scopes: [openid, profile, email]
      roles_claim: "{claim}"
      roles_org: "{z['org']}"
      roles: {{owner: admin, admin: admin, editor: editor, viewer: viewer}}
      end_session: true
"""

    central = lambda pad: "".join(pad + x + "\n" for x in ("vigia_central:", f"  url: {vigia}", "  token_env: VIGIA_CENTRAL_TOKEN"))
    name = lambda m: f"{m} ({c['ORG_SLUG']})"
    texts = {
        "monitora": f"""settings:
  lang: {c['LANGUAGE']}
{central('  ')}  instance: {name('monitora')}
  # channels for the alerts (their secrets go in config/monitora-worker.env):
  # mastodon: {{url: https://mastodon.example, target: ops}}
  # ntfy: {{url: https://ntfy.example}}

hosts:
  - alias: local        # this machine
  # - alias: db-1       # any Host of the ~/.ssh/config of who runs ./vigia

panel:
  base_url: {url('monitora')}
  tokens_file: db/tokens.json
  trusted_proxies: {c['SUBNET']}
  sign_in:
    providers_file: /config/auth.yaml
    sessions_file: db/sessions.json
""",
        "rastreia": f"""first_run_days: 30
{central('')}  instance_name: {name('rastreia')}

daily_summary:
  timezone: {c['TIMEZONE']}

sources:
  kev: {{}}
  ghsa: {{}}
  nvd:
    # a free key makes it ten times faster: NVD_API_KEY in config/rastreia-worker.env, and here
    # api_key_env: NVD_API_KEY
    max_age_days: 90

enrich:
  debian:
    releases: [trixie]

notifiers: {{}}

# what to follow: change it to what you run (also on the panel, Products)
products:
  - name: Linux kernel
    cpes: ["cpe:2.3:o:linux:linux_kernel"]
    kev: ["^Linux Kernel"]
    debian_packages: [linux]
  - name: Docker
    cpes: ["cpe:2.3:a:docker:docker", "cpe:2.3:a:docker:engine", "cpe:2.3:a:mobyproject:moby"]
    github_repos: [moby/moby, docker/cli]
    kev: [Docker]
  - name: PostgreSQL
    cpes: ["cpe:2.3:a:postgresql:postgresql"]
    kev: [PostgreSQL]

panel:
  base_url: {url('rastreia')}
  lang: {c['LANGUAGE']}
  timezone: {c['TIMEZONE']}
  trusted_proxies: ["{c['SUBNET']}"]
  sign_in:
    providers_file: /config/auth.yaml
    sessions_file: /data/sessions.json
""",
        "atualiza": f"""lang: {c['LANGUAGE']}
timezone: {c['TIMEZONE']}

worker:
  sources: [watch]      # add ssh and k8s once their part is set (the link above)
  report: daily 9
  report_url: {url('atualiza')}
  # ssh:                # the key and known_hosts go in config/atualiza-ssh
  #   key_file: /ssh/id_ed25519
  #   known_hosts_file: /ssh/known_hosts
{central('  ')}    instance_name: {name('atualiza')}

panel:
  base_url: {url('atualiza')}
  trusted_proxies: ["{c['SUBNET']}"]
  sign_in:
    providers_file: /config/auth.yaml
    sessions_file: /audit/sessions.json

# what to follow besides containers: change it to what you run
watch:
  - name: zitadel
    current: {read_env('state/versions')['ZITADEL_IMAGE'].rsplit(':v', 1)[-1]}
    kind: github
    target: zitadel/zitadel
""",
        "registra": f"""base_url: {url('registra')}
lang: {c['LANGUAGE']}
trusted_proxies: ["{c['SUBNET']}"]
sign_in:
  providers_file: /config/auth.yaml
{central('')}instance_name: {name('registra')}
"""}
    # the additional ones share their first and last keys, the sign-in among them
    more = lambda m, own: f"""base_url: {url(m)}
lang: {c['LANGUAGE']}
timezone: {c['TIMEZONE']}
trusted_proxies: ["{c['SUBNET']}"]
{central('')}instance: {name(m)}

{own}
{auth(m)}"""
    texts |= {
        "fareja": more("fareja", """# The forges to look at. Each needs a read-only token of an administrator, in
# config/fareja-worker.env under the name token_env gives:
# (GitLab: read_api and read_repository. Forgejo: read:admin, read:repository, read:user and
# read:organization.) Put yours in place of the [], like this:
forges: []
#  - name: gitlab
#    kind: gitlab                     # gitlab | forgejo
#    url: https://gitlab.example.org
#    token_env: FAREJA_GITLAB_TOKEN
#    trusted: [ours/]                 # path prefixes of your own projects
"""),
        "inspeciona": more("inspeciona", """# The clusters that may deliver here. What reads each one runs in it: see the README of instala,
# "Inspeciona".
clusters:
  - name: main
"""),
        "valida": more("valida", f"""# What may be tested: an address has to be in one of these domains, or inside one. Only what is
# yours, or what you have permission to test. The targets themselves are on the panel.
targets:
  domains: [{c['DOMAIN']}]

# ceilings: what you set on the panel stays below them
scan:
  window: "01:00-06:00"
  max_rate: 20

scanner:
  url: http://valida:8080
  token_env: VALIDA_SCANNER_TOKEN
"""),
        "atende": more("atende", """every_minutes: 10

# Where the work is done, and the forges with the mirrors. Their tokens go in
# config/atende-worker.env, under the name token_env gives; without one GitHub hides the security alerts.
# gitlab:
#   url: https://gitlab.example.org
sources: []   # put yours in place of the [], like this:
#  - name: github
#    kind: github                     # github | forgejo (with url:)
#    token_env: ATENDE_GITHUB_TOKEN
repos: []     # and here
#  - name: app
#    gitlab: group/app
#    mirrors: {github: example/app}
""")}
    for m in c["modules"]:
        if m not in MORE:   # these keep the sign-in in a file of its own
            generated(f"config/{m}/auth.yaml", f"# {m}'s sign-in: the same as the central panel's. Written by ./vigia up; yours to edit.\n" + auth(m))
        generated(f"config/{m}/{m}.yaml", HEAD.format(app=m) + texts[m])


{"prepare": prepare, "settings": settings, "sql": sql}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
