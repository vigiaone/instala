"""What can be checked without Docker: vigia.conf, the files written, the compose file's promises.
   python3 tests/unit.py"""
import json, os, re, shutil, stat, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOOD = {"DOMAIN": "vigia.test", "ADMIN_EMAIL": "ana@vigia.test", "ADMIN_NAME": "Ana Souza", "ORG_SLUG": "demo", "ORG_NAME": "Demo & Co"}


class Case(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        for f in ("versions", "Caddyfile"):
            shutil.copy(os.path.join(REPO, f), self.d)
        self.conf()

    def conf(self, **kv):
        with open(self.p("vigia.conf"), "w") as f:
            f.write("".join(f"{k}={v}\n" for k, v in {**GOOD, **kv}.items()))

    def p(self, *a):
        return os.path.join(self.d, *a)

    def read(self, *a):
        with open(self.p(*a)) as f:
            return f.read()

    def run_(self, what, ok=True):
        r = subprocess.run([sys.executable, os.path.join(REPO, "lib/setup.py"), what], capture_output=True, text=True,
                           env={**os.environ, "INSTALA_ROOT": self.d, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def central(self):
        with open(self.p("state/central.json"), "w") as f:
            json.dump({k: "1" for k in ("project", "client_id", "org", "people", "admin", "admin_org")}, f)

    def env(self, *a):
        return dict(x.split("=", 1) for x in self.read(*a).splitlines())


class Conf(Case):
    def test_refused(self):
        for bad in ({"DOMAIN": "example.org"}, {"DOMAIN": ""}, {"DOMAIN": "a b.org"}, {"DOMAIN": "vigia.test\nX=1"},
                    {"ORG_NAME": 'a"\nroles: x'}, {"ORG_NAME": "$(id)"}, {"ORG_SLUG": "people"}, {"ORG_SLUG": "A;B"},
                    {"MODULES": "monitora nope"}, {"TLS": "off"}, {"UNKNOWN": "1"}, {"TIMEZONE": "a: b"},
                    {"BIND_ADDRESS": "x"}, {"SMTP_HOST": "mail.vigia.test", "SMTP_FROM": "nobody"}):
            with self.subTest(bad):
                self.conf(**bad)
                self.assertIn("error:", self.run_("prepare", ok=False))
                self.assertFalse(os.path.exists(self.p("state/secrets.env")))

    def test_domain_is_for_good(self):
        self.run_("prepare")
        self.conf(DOMAIN="other.test")
        self.assertIn("can't change", self.run_("prepare", ok=False))


class Written(Case):
    def test_secrets_made_once_and_closed(self):
        self.run_("prepare")
        s = self.read("state/secrets.env")
        self.run_("prepare")
        self.assertEqual(s, self.read("state/secrets.env"))
        v = self.env("state/secrets.env")
        self.assertEqual(len(v["ZITADEL_MASTERKEY"]), 32)
        self.assertEqual(len(set(v.values())), len(v))
        for base, _, files in os.walk(self.p("state")):
            for f in files:
                m = stat.S_IMODE(os.stat(os.path.join(base, f)).st_mode)
                self.assertEqual(m, 0o644 if f.endswith(".caddy") else 0o600, f)
        self.assertEqual(stat.S_IMODE(os.stat(self.p("state")).st_mode), 0o700)
        # compose.env goes into `docker compose config` and the labels: no secret in it
        shown = self.read("state/compose.env")
        self.assertFalse([k for k, x in v.items() if x and x in shown])

    def test_each_service_gets_only_its_own(self):
        self.run_("prepare")
        s = self.env("state/secrets.env")
        for who, never in (("monitora", ["RASTREIA_SECRET", "DB_ZITADEL", "ZITADEL_MASTERKEY", "INVITES_TOKEN"]),
                           ("rastreia", ["RASTREIA_WORKER_KEY"]), ("atualiza", ["ATUALIZA_WORKER_KEY"]),
                           ("invites", ["DB_CENTRALIZA", "CENTRALIZA_SECRET"]),
                           ("fareja-worker", ["FAREJA_SECRET", "FAREJA_AUTH_KEY"]), ("atende-worker", ["ATENDE_SECRET", "ATENDE_AUTH_KEY"]), ("login", ["ZITADEL_MASTERKEY"])):
            text = self.read(f"state/env/{who}.env")
            for k in never:
                self.assertNotIn(s[k], text, f"{who} holds {k}")

    def test_the_scanner_holds_one_token(self):
        self.run_("prepare")
        self.assertEqual(list(self.env("state/env/valida-scanner.env")), ["VALIDA_SCANNER_TOKEN"])

    def test_an_older_installation_learns_the_new_images(self):
        self.run_("prepare")
        old = "".join(x + "\n" for x in self.read("state/versions").splitlines() if not x.startswith("FAREJA_")).replace(
            "REGISTRA_IMAGE=", "REGISTRA_IMAGE=old/")
        with open(self.p("state/versions"), "w") as f:
            f.write(old)
        self.run_("prepare")
        now = self.env("state/compose.env")
        self.assertIn("/fareja:", now["FAREJA_IMAGE"])
        self.assertTrue(now["REGISTRA_IMAGE"].startswith("old/"))   # until ./vigia upgrade

    def test_every_module_has_its_settings(self):
        every = "monitora rastreia atualiza registra fareja inspeciona valida atende"
        self.conf(MODULES=every)
        self.run_("prepare"); self.central(); self.run_("settings")
        for m in every.split():
            text = self.read(f"config/{m}/{m}.yaml")
            self.assertIn(f"https://{m}.vigia.test", text)
            both = text + (self.read(f"config/{m}/auth.yaml") if os.path.exists(self.p(f"config/{m}/auth.yaml")) else "")
            self.assertEqual(both.count(f"client_id_env: {m.upper()}_LOGIN_CLIENT_ID"), 1)
            self.assertNotIn("{c[", both)

    def test_own_secrets_are_added_never_replaced(self):
        self.run_("prepare")
        with open(self.p("config/rastreia-worker.env"), "w") as f:
            f.write("NVD_API_KEY=abc\n")
        self.run_("prepare")
        self.assertEqual(self.env("state/env/rastreia-worker.env")["NVD_API_KEY"], "abc")
        with open(self.p("config/rastreia-worker.env"), "w") as f:
            f.write("RASTREIA_WORKER_KEY=abc\n")
        self.run_("prepare", ok=False)

    def test_edited_settings_stay(self):
        self.run_("prepare"); self.central(); self.run_("settings")
        y = "config/rastreia/rastreia.yaml"
        self.conf(TIMEZONE="America/Sao_Paulo")
        self.run_("prepare"); self.run_("settings")
        self.assertIn("America/Sao_Paulo", self.read(y))       # untouched: follows vigia.conf
        with open(self.p(y), "a") as f:
            f.write("# mine\n")
        self.run_("settings")
        self.assertFalse(os.path.exists(self.p(y + ".new")))   # nothing new from us: nothing said
        self.conf(TIMEZONE="Europe/Lisbon")
        self.run_("prepare")
        self.assertIn("you edited it", self.run_("settings"))
        self.assertIn("# mine", self.read(y))
        self.assertIn("Europe/Lisbon", self.read(y + ".new"))
        self.assertNotIn("you edited it", self.run_("settings"))   # said once

    def test_a_changed_setting_restarts_only_its_app(self):
        self.run_("prepare"); self.central(); self.run_("settings"); self.run_("prepare")
        a = self.env("state/compose.env")
        with open(self.p("config/registra/registra.yaml"), "a") as f:
            f.write("# x\n")
        self.run_("prepare")
        b = self.env("state/compose.env")
        self.assertEqual([k for k in b if a[k] != b[k]], ["HASH_REGISTRA"])

    def test_sql(self):
        self.run_("prepare")
        sql = self.run_("sql")
        self.assertNotRegex(sql, r"(?i)\bdrop\b")
        self.assertEqual(sql.count("WHERE NOT EXISTS"), 20)


class Compose(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(REPO, "compose.yml")) as f:
            self.text = f.read()

    def test_only_caddy_faces_the_outside(self):
        text = "\n".join(x for x in self.text.splitlines() if "user:" not in x)
        ports = re.findall(r'"([^"\n]*:\d+(?:/udp)?)"', text)
        outside = [p for p in ports if p.startswith("${BIND_ADDRESS}")]
        self.assertEqual(len(outside), 3)
        self.assertEqual([p for p in ports if p not in outside and re.match(r"[\d$]", p) and not p.startswith("127.0.0.1:")], [])

    def test_the_scanner_sees_no_other_service(self):
        block = self.text.split("\n  valida-scanner:\n")[1].split("\n\n")[0]
        self.assertIn("networks: [scan]", block)
        self.assertEqual(len(re.findall(r"networks: \[.*\bscan\b.*\]", self.text)), 2)   # it and valida

    def test_versions_are_pinned(self):
        with open(os.path.join(REPO, "versions")) as f:
            images = dict(x.strip().split("=", 1) for x in f if x.strip() and not x.startswith("#"))
        self.assertEqual(set(images), set(re.findall(r"image: \$\{(\w+)\}", self.text)) | {"PYTHON_IMAGE"})
        for k, v in images.items():
            self.assertRegex(v, r":v?\d", k)
            self.assertNotIn(":latest", v)


if __name__ == "__main__":
    unittest.main()
