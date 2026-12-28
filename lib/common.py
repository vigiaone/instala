"""What the installer's Python parts share. They run in a container, as the person's own user, with
the repository mounted at /w: standard library only."""
import hashlib, json, os, re, sys

ROOT = os.environ.get("INSTALA_ROOT", "/w")
MAIN = ["monitora", "rastreia", "atualiza", "registra"]
MORE = ["fareja", "inspeciona", "valida", "atende"]   # a panel, a worker and one settings file each
MODULES = MAIN + MORE
KEYS = ["DOMAIN", "ADMIN_EMAIL", "ADMIN_NAME", "ORG_SLUG", "ORG_NAME", "MODULES", "LANGUAGE", "TIMEZONE",
        "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_FROM", "TLS", "BIND_ADDRESS", "SUBNET", "POSTGRES_PORT"]
DEFAULTS = {"LANGUAGE": "en", "TIMEZONE": "UTC", "SMTP_HOST": "", "SMTP_PORT": "587", "SMTP_USER": "", "SMTP_FROM": "",
            "TLS": "acme", "BIND_ADDRESS": "0.0.0.0", "SUBNET": "172.31.250.0/24", "POSTGRES_PORT": "15432",
            "MODULES": " ".join(MAIN)}


def die(msg):
    sys.exit("error: " + msg)


def path(*p):
    return os.path.join(ROOT, *p)


def read_env(name):
    """KEY=value lines of a file, as they are (no quotes, no expansion)."""
    out = {}
    try:
        with open(path(name)) as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    die(f"{name} line {n}: not KEY=value")
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return out


def write(name, text, mode=0o600):
    """Whole file at once: written beside and renamed."""
    p = path(name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, p)


def write_env(name, values):
    for k, v in values.items():
        if "\n" in v:
            die(f"{k}: more than one line")
    write(name, "".join(f"{k}={v}\n" for k, v in values.items()))


def conf():
    """vigia.conf, checked. Every value ends up in YAML, in SQL or in a compose file, so what each
    may hold is narrow."""
    if not os.path.exists(path("vigia.conf")):
        die("no vigia.conf: cp vigia.conf.example vigia.conf and fill it in")
    given = read_env("vigia.conf")
    unknown = sorted(set(given) - set(KEYS))
    if unknown:
        die("vigia.conf: unknown " + ", ".join(unknown))
    c = {**DEFAULTS, **{k: v for k, v in given.items() if v or k.startswith("SMTP_")}}
    if not c["SMTP_PORT"]:
        c["SMTP_PORT"] = "587"
    host = r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
    mail = r"[A-Za-z0-9._%+-]+@" + host[len("(?=.{1,253}$)"):]
    text = r"[^\"\\$`{}\x00-\x1f]{1,100}"
    rules = {"DOMAIN": host, "ADMIN_EMAIL": mail, "ADMIN_NAME": text, "ORG_SLUG": r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?",
             "ORG_NAME": text, "LANGUAGE": "en|pt", "TIMEZONE": r"[A-Za-z0-9_+/-]{1,50}", "TLS": "acme|internal",
             "BIND_ADDRESS": r"\d{1,3}(\.\d{1,3}){3}", "SUBNET": r"\d{1,3}(\.\d{1,3}){3}/\d{1,2}",
             "POSTGRES_PORT": r"\d{2,5}", "SMTP_PORT": r"\d{2,5}"}
    if c["SMTP_HOST"]:
        rules.update({"SMTP_HOST": host, "SMTP_FROM": mail, "SMTP_USER": r"[^\s\"\\$]{0,200}"})
    for k, rx in rules.items():
        if not re.fullmatch(rx, c.get(k, "")):
            die(f"vigia.conf: {k} is missing or not valid")
    if c["DOMAIN"].endswith("example.org"):
        die("vigia.conf: DOMAIN is still the example's")
    if c["ORG_SLUG"] in ("vigia", "people"):
        die("vigia.conf: ORG_SLUG can't be vigia or people (the sign-in uses both)")
    c["modules"] = [m for m in c["MODULES"].replace(",", " ").split()]
    bad = [m for m in c["modules"] if m not in MODULES]
    if bad:
        die("vigia.conf: MODULES: unknown " + ", ".join(bad))
    c["login"], c["vigia"] = "login." + c["DOMAIN"], "vigia." + c["DOMAIN"]
    return c


def fixed(c):
    """What can't change after the first `up`: names people, tokens and the database hang from."""
    was = read_env("state/compose.env")
    for k in ("DOMAIN", "ADMIN_EMAIL", "ORG_SLUG"):
        if was.get(k, c[k]) != c[k]:
            die(f"vigia.conf: {k} was {was[k]} and can't change on an installed stack")


def generated(name, text, mode=0o644):
    """Writes a settings file that people edit: only while it is still what we wrote last. An edited
    one stays, and the new version goes beside it as <name>.new when it changed."""
    marks = json.loads(open(path("state/generated.json")).read()) if os.path.exists(path("state/generated.json")) else {}
    h = lambda s: hashlib.sha256(s.encode()).hexdigest()
    p = path(name)
    if os.path.exists(p):
        now = open(p).read()
        if now == text:
            if marks.get(name) != h(text):
                marks[name] = h(text)
                write("state/generated.json", json.dumps(marks, indent=1))
            return
        if h(now) != marks.get(name):
            if h(text) not in (marks.get(name), marks.get(name + ".new")):   # we have something new to say
                write(name + ".new", text, mode)
                marks[name + ".new"] = h(text)
                write("state/generated.json", json.dumps(marks, indent=1))
                print(f"  {name}: you edited it, so it stays; what we would write is in {name}.new")
            return
    write(name, text, mode)
    marks[name] = h(text)
    write("state/generated.json", json.dumps(marks, indent=1))
    print("  wrote " + name)
