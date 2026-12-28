#!/usr/bin/env bash
# The whole stack from zero, in a temporary directory, on 127.0.0.1 with its own certificate
# authority: install, repeat, edit, repair, back up, restore, and an upgrade that fails on purpose.
# On Linux, with "127.0.0.1 vigia.vigia.test" in /etc/hosts, monitora's runner is tested too.
# Needs Docker, ports 80, 443 and 15432. KEEP=1 leaves it running and says where.
set -euo pipefail
cd "$(dirname "$0")/.."
docker info >/dev/null
[ -z "$(docker ps -aq --filter label=com.docker.compose.project=vigia)$(docker volume ls -q --filter label=com.docker.compose.project=vigia)" ] ||
  { echo "there is a vigia stack on this machine: not touching it" >&2; exit 1; }
BASE=${E2E_DIR:-$(mktemp -d)}; D=$BASE/instala; mkdir -p "$D"
cp -R Caddyfile compose.yml lib versions vigia "$D"; cd "$D"
end() {
  rc=$?
  [ $rc = 0 ] || { echo "--- last output"; tail -40 "$D/out" 2>/dev/null || true; }
  if [ -n "${KEEP:-}" ]; then echo "kept in $D"; exit $rc; fi
  docker compose --env-file state/compose.env -f compose.yml --profile '*' down -v --remove-orphans >/dev/null 2>&1 || true
  if command -v crontab >/dev/null && grep -qF "$D/monitora" <<<"$(crontab -l 2>/dev/null)"; then crontab -l | { grep -vF "$D/monitora" || true; } | crontab -; fi
  rm -rf "$D"; exit $rc
}
trap end EXIT
cat > vigia.conf <<TXT
DOMAIN=vigia.test
ADMIN_EMAIL=ana@vigia.test
ADMIN_NAME=Ana Souza
ORG_SLUG=demo
ORG_NAME=Demo & Co
MODULES=${MODULES:-monitora rastreia atualiza registra fareja inspeciona valida atende}
TLS=internal
BIND_ADDRESS=127.0.0.1
TXT
: > all
run() { ./vigia "$@" > out 2>&1; local rc=$?; cat out >> all; return $rc; }
ids() { docker ps --filter label=com.docker.compose.project=vigia --format '{{.Label "com.docker.compose.service"}} {{.ID}}' | sort; }
orgs() { docker exec vigia-centraliza-1 /centraliza org list; }
ok() { echo "ok   $*  (${SECONDS}s)"; }
fail() { echo "FAIL $*"; exit 1; }

run up || fail "first up"
[ -s state/first-sign-in.txt ] || fail "no first sign-in file"
ok "installed from zero, every check passed"

if [ "$(uname -s)" = Linux ] && grep -q ' vigia.vigia.test' /etc/hosts; then
  [ "$(crontab -l | grep -cF "$D/monitora")" = 2 ] || fail "monitora is not in the crontab"
  seen=$(docker exec vigia-centraliza-1 /centraliza install list demo)
  grep -qE 'monitora.*20[0-9]{2}-' <<<"$seen" || fail "monitora's first round did not reach the central panel: $seen"
  ok "monitora measured this machine and the central panel has it"
fi

# the additional modules say how their worker is, and valida its scanner
for m in fareja inspeciona valida atende; do
  t=$(docker exec "vigia-$m-1" "/$m" token add e2e --days 1)
  for i in $(seq 1 24); do
    h=$(printf '%s' "$t" | docker run --rm -i --network vigia_web "$(sed -n 's/^PYTHON_IMAGE=//p' versions)" python -c '
import json, sys, urllib.error, urllib.request
r = urllib.request.Request(f"http://{sys.argv[1]}:8080/api/v1/health", headers={"Authorization": "Bearer " + sys.stdin.read().strip()})
try: b = urllib.request.urlopen(r).read()
except urllib.error.HTTPError as e: b = e.read()
print(*(k + "=" + v["status"] for k, v in sorted(json.loads(b).get("checks", {}).items())))' "$m")
    if [ "$m" = valida ]; then grep -q 'scanner=ok.*worker=ok' <<<"$h" && break; else grep -q 'worker=ok' <<<"$h" && break; fi
    [ "$i" -lt 24 ] || fail "$m's worker: $h"
    sleep 5
  done
  docker exec "vigia-$m-1" "/$m" token revoke "$(docker exec "vigia-$m-1" "/$m" token list | awk '$2=="e2e" {print $1}')" >/dev/null
done
ok "the additional modules' workers, and valida's scanner, are at work"

ids > before; run up || fail "second up"; ids > after
cmp before after || fail "the second up made containers again"
ok "a second up changes nothing"

echo "# edited" >> config/registra/registra.yaml
ids > before; run restart || fail restart; ids > after
[ "$(comm -13 before after | cut -d' ' -f1)" = registra ] || fail "restart touched something else: $(comm -3 before after)"
ok "an edited file restarts only its app"

sed -i.bak 's/^ATUALIZA_CENTRAL_TOKEN=.*/ATUALIZA_CENTRAL_TOKEN=vo1_wrong/' state/secrets.env; rm state/secrets.env.bak
sed -i.bak 's/^VALIDA_SCANNER_TOKEN=.*/VALIDA_SCANNER_TOKEN=wrong/' state/secrets.env; rm state/secrets.env.bak
run status && fail "status did not see a refused token"
run connect || fail connect
ok "connect replaces a refused token"

# mail: the account is made at the sign-in, and a changed password replaces it (no mail is sent)
smtp() { docker run --rm -i --network vigia_web "$(sed -n 's/^PYTHON_IMAGE=//p' versions)" python -c '
import json, sys, urllib.request
r = urllib.request.Request("http://zitadel:8080/admin/v1/smtp/_search", b"{}", {"Authorization": "Bearer " + sys.stdin.read().strip(), "Host": "login.vigia.test", "X-Forwarded-Proto": "https", "Content-Type": "application/json"})
print(*(c["id"] + ":" + c["state"][12:] + ":" + c["host"] for c in json.load(urllib.request.urlopen(r)).get("result", [])))' < state/setup.pat; }
printf 'SMTP_HOST=mail.vigia.test\nSMTP_USER=vigia\nSMTP_FROM=vigia@vigia.test\n' >> vigia.conf
run connect && fail "connect without the mail password"
grep -q './vigia smtp-password' out || fail "it does not say how to give the mail password"
echo "SMTP_PASSWORD=first-mail-password" >> state/secrets.env; run connect || fail "connect with mail"
one=$(smtp); grep -qE '^[0-9]+:ACTIVE:mail.vigia.test:587$' <<<"$one" || fail "mail at the sign-in: $one"
sed -i.bak 's/^SMTP_PASSWORD=.*/SMTP_PASSWORD=second-mail-password/' state/secrets.env; rm state/secrets.env.bak; run connect || fail "connect with another password"
sleep 2; two=$(smtp); grep -qE '^[0-9]+:ACTIVE:mail.vigia.test:587$' <<<"$two" || fail "mail at the sign-in, the second time: $two"
[ "$one" != "$two" ] || fail "the old mail account stayed: $one"
ok "the mail account is made, and made again when its password changes"

run backup || fail backup
B=$(ls -d backups/*); [ "$(find "$B" -type f ! -perm 600 | wc -l)" -eq 0 ] || fail "the backup is readable by others"
docker exec vigia-centraliza-1 /centraliza org add after "After the backup" >/dev/null
run restore "$B" --yes || fail restore
grep -q '^.*demo' <<<"$(orgs)" || fail "the organization is gone"
grep -q 'after' <<<"$(orgs)" && fail "restore kept what came after the backup"
# monitora's is empty, and so not kept, where nothing measures
[ "$(docker exec vigia-postgres-1 psql -U postgres -Atc "SELECT count(*) FROM pg_database WHERE datname LIKE '%_before_%'")" -ge 5 ] || fail "restore did not keep the databases it replaced"
ok "restore goes back, and keeps what it replaced"

docker exec vigia-centraliza-1 /centraliza org add kept "Before the upgrade" >/dev/null
sed -i.bak "s|^REGISTRA_IMAGE=.*|REGISTRA_IMAGE=$(sed -n 's/^BUSYBOX_IMAGE=//p' versions)|" versions; rm versions.bak
run upgrade && fail "a broken version passed"
grep -q 'the stack is back as it was' out || fail "the upgrade did not go back"
grep -q '^REGISTRA_IMAGE=.*/registra:' state/versions || fail "the broken version stayed"
grep -q kept <<<"$(orgs)" || fail "the upgrade lost data"
run status || fail "status after going back"
ok "an upgrade that fails goes back by itself"

sed -i.bak 's/^MODULES=.*/MODULES=registra/' vigia.conf; rm vigia.conf.bak
run up || fail "up with one module"
[ "$(ids | cut -d' ' -f1 | tr '\n' ' ')" = "caddy centraliza invites login postgres registra zitadel " ] || fail "left running: $(ids)"
docker volume inspect vigia_rastreia >/dev/null || fail "the module's data is gone"
! command -v crontab >/dev/null || ! grep -qF "$D/monitora" <<<"$(crontab -l 2>/dev/null)" || fail "monitora is still in the crontab"
ok "a module taken out stops and keeps its data"

while IFS='=' read -r k v; do
  [ "${#v}" -lt 16 ] || ! grep -qF -- "$v" all || fail "$k was printed"
done < <(cat state/secrets.env; printf 'SETUP=%s\n' "$(cat state/setup.pat)")
ok "no secret on the screen"
