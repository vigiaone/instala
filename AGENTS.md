# AGENTS.md — instala

A bash command (`vigia`), Python that runs in a container (`lib/`) and one compose file. If you came to
**install** Vigia for someone, follow `skills/vigia-install/SKILL.md`; this file is for changing the repository.

## Commands

```sh
shellcheck -x vigia tests/*.sh
python3 tests/unit.py        # no Docker, seconds
tests/e2e.sh                 # Docker: a whole stack from zero, in a temporary directory, on 127.0.0.1
```

`tests/e2e.sh` uses the compose project `vigia` and ports 80, 443 and 15432. It refuses to run beside an
installation, and removes only what it made.

## Where things are

| Path | What |
|---|---|
| `vigia` | the commands, and the order of the installation |
| `lib/setup.py` | secrets, env files and the modules' YAML |
| `lib/central.py` | what Zitadel needs |
| `lib/verify.py` | does it work? The same checks for `up`, `status`, `connect` and `upgrade` |
| `lib/check.py` | `vigia.conf`, DNS and mail before installing |
| `versions` | the images, pinned and tested together |

## Rules

1. The host needs only bash, Docker, git and cron. Anything else runs in a container. bash 3.2 and Linux.
2. A secret never goes on the screen, on a command line or into `state/compose.env`. Error messages never
   quote a request's body.
3. Every step can run twice. The second `up` changes nothing.
4. Never delete a database or a volume. `restore` renames; it drops only a database without tables.
5. A file the person edited is never overwritten (`common.generated`).
6. Only Caddy publishes a port to the outside. Each container gets only its own secrets: `tests/unit.py`
   checks both.
7. A value of `vigia.conf` ends up in YAML, SQL and compose: a new key needs a rule in `common.conf`.
8. Zitadel 4.22: an SMTP configuration is made new, never updated; `init zitadel` runs once, on an empty
   database; `FIRSTINSTANCE_*` counts only on the first start; what was just made may be missing from a
   search for a moment, so use the id the creation returns.
9. Change `versions` only with `tests/e2e.sh` green: the modules' settings have strict keys.
10. A module is in `common.MODULES`, `setup.py`, `compose.yml` (service, volume, Caddy's alias, `volumes-init`),
    `versions` and, in `vigia`, `services`, `up`, `DBS` and `VOLUMES`. An installation older than the module has
    neither its image nor its database: `backup` and `restore` cope with that.
11. English in the repository; Portuguese only in `docs/guide.pt.md`, which changes with the README.
