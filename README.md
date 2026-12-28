# instala

Installs the whole [Vigia](https://vigia.one) stack on one machine with Docker: the central panel, its
sign-in, the modules you choose, one PostgreSQL and HTTPS for all of them.

Guia em português: [docs/guide.pt.md](docs/guide.pt.md)

## Contents

- [What you get](#what-you-get)
- [What you need](#what-you-need)
- [Install](#install)
- [Day to day](#day-to-day)
- [Settings](#settings)
- [Monitora](#monitora)
- [The additional modules](#the-additional-modules)
- [Backup and restore](#backup-and-restore)
- [Upgrade](#upgrade)
- [What it protects, and what it doesn't](#what-it-protects-and-what-it-doesnt)
- [Development](#development)
- [License](#license)

## What you get

| Address | What it is |
|---|---|
| `https://vigia.<domain>` | the central panel, [centraliza](https://gitlab.gutocarvalho.net/open/vigia/centraliza): every module on one page |
| `https://login.<domain>` | the sign-in ([Zitadel](https://zitadel.com)), one account for every panel, with a second factor |
| `https://monitora.<domain>` | [monitora](https://gitlab.gutocarvalho.net/open/vigia/monitora): is everything up? |
| `https://rastreia.<domain>` | [rastreia](https://gitlab.gutocarvalho.net/open/vigia/rastreia): is anything vulnerable? |
| `https://atualiza.<domain>` | [atualiza](https://gitlab.gutocarvalho.net/open/vigia/atualiza): is anything behind? |
| `https://registra.<domain>` | [registra](https://gitlab.gutocarvalho.net/open/vigia/registra): what was updated? |

And four additional modules, for those who have what they look after. Put them in `MODULES`:

| Address | What it is |
|---|---|
| `https://fareja.<domain>` | [fareja](https://gitlab.gutocarvalho.net/open/vigia/fareja): is anyone abusing your GitLab or Forgejo? |
| `https://inspeciona.<domain>` | [inspeciona](https://gitlab.gutocarvalho.net/open/vigia/inspeciona): is the Kubernetes cluster safe? |
| `https://valida.<domain>` | [valida](https://gitlab.gutocarvalho.net/open/vigia/valida): what would a stranger find in your web addresses? |
| `https://atende.<domain>` | [atende](https://gitlab.gutocarvalho.net/open/vigia/atende): is anyone waiting for an answer on your mirrors? |

Only Caddy, which holds the certificates, listens to the outside. Each module keeps its own panel and
its own database, and reports to the central one.

## What you need

- A Linux machine, amd64 or arm64, with 2 GB of memory (4 is comfortable, and the least with
  `valida`) and 10 GB of disk.
- Docker with Compose 2.24 or newer, git and cron, and a user that may run Docker.
- A DNS record for `*.<domain>` that leads to the machine, with ports 80 and 443 open to the internet
  (Let's Encrypt checks them). On a private network, set `TLS=internal`.
- A mail account, for invitations and password resets. You can add it later.

## Install

```sh
git clone https://gitlab.gutocarvalho.net/open/vigia/instala.git && cd instala
cp vigia.conf.example vigia.conf     # domain, your e-mail, your organization, the modules
./vigia smtp-password                # only with SMTP_USER in vigia.conf
./vigia check                        # is this machine ready? Changes nothing
./vigia up
```

`up` ends by checking each address, each sign-in and each module's token. Your first sign-in is in
`state/first-sign-in.txt`: open the address, choose a new password and a second factor, and delete the
file.

With an agent, open it in this directory and ask:

> Follow `skills/vigia-install/SKILL.md` and install Vigia on this machine.

If something fails, read the message, fix it and run `./vigia up` again: it goes on from where it was.

## Day to day

| Command | What it does |
|---|---|
| `./vigia status` | what is running, and whether it works |
| `./vigia up` | applies what changed in `vigia.conf`, such as a module more or less |
| `./vigia restart` | applies what you edited in `config/` |
| `./vigia connect` | checks each module's sign-in and token, and makes again what is missing |
| `./vigia backup` | databases, settings and secrets, to `backups/<date>/` |
| `./vigia restore DIR` | puts a backup back |
| `./vigia upgrade` | backup, new versions, and back again if they fail |
| `./vigia logs SERVICE` | the last lines of a service's log |

A module you take out of `MODULES` stops, and its data stays.

## Settings

`vigia.conf` holds what is common to the stack. The domain, the administrator's e-mail and
`ORG_SLUG` can't change after the first `up`.

Each module's own settings are in `config/<module>/<module>.yaml`, written once with what works from
the start. They are yours to edit: the products `rastreia` follows, the hosts `monitora` measures, what
`atualiza` watches. Once you change a file the installer leaves it alone, and when it would write
something else it says so and puts it beside, in a `.new` file.

A module's extra secrets, such as a bot's token, go in a file that only the installer reads and hands to
that service:

| File | For |
|---|---|
| `config/monitora-worker.env` | `MONITORA_MASTODON_TOKEN`, `MONITORA_NTFY_TOPIC`... |
| `config/rastreia-worker.env` | `NVD_API_KEY`, `RASTREIA_MASTODON_TOKEN`... |
| `config/atualiza-worker.env` | `ATUALIZA_GITHUB_TOKEN`, `ATUALIZA_MASTODON_TOKEN`... |
| `config/registra.env` | `REGISTRA_MASTODON_TOKEN` |
| `config/fareja-worker.env` | `FAREJA_GITLAB_TOKEN`, `FAREJA_FORGEJO_TOKEN` |
| `config/atende-worker.env` | `ATENDE_GITHUB_TOKEN`, `ATENDE_FORGEJO_TOKEN`, `ATENDE_MASTODON_TOKEN`... |

Make them with `chmod 600`, then `./vigia restart`.

## Monitora

Its panel is a container. What measures, `monitora run`, stays on the machine, because it uses SSH keys
and those never go into a container. `up` takes the program out of the same image, puts it in
`monitora/` and adds two lines to the crontab of the user who ran it. It begins by measuring this
machine; add others to `hosts` in `config/monitora/monitora.yaml`, by their names in `~/.ssh/config`.

On macOS only the panel is installed: nothing measures there.

## The additional modules

`up` installs them running and empty: each one needs to know what to look at. Edit its file and run
`./vigia restart`.

**Fareja.** List your forges in `forges`, in `config/fareja/fareja.yaml`, and put each one's read-only
administrator token in `config/fareja-worker.env`. The first round runs at midnight; an administrator can
ask for one on the panel.

**Inspeciona.** What reads the cluster runs inside it and delivers to this panel over HTTPS, so the
cluster has to reach `https://inspeciona.<domain>`. Make its token, which only delivers and only for the
cluster `main`:

```sh
docker exec vigia-inspeciona-1 /inspeciona token add main --days 365 --scope collections:write --scope cluster:main
```

Then follow [The collector](https://gitlab.gutocarvalho.net/open/vigia/inspeciona#the-collector). It also needs
[trivy-operator](https://github.com/aquasecurity/trivy-operator) in the cluster.

**Valida.** `targets.domains`, in `config/valida/valida.yaml`, says what may be tested, and begins with your
own domain. Test only what is yours, or what you have permission to test. Add each target on the panel; its
tests run between 01:00 and 06:00. The scanner is on a network of its own, without the database or the
sign-in, and `up` makes its token.

**Atende.** List the forges with the mirrors in `sources` and the repositories in `repos`, in
`config/atende/atende.yaml`. The tokens go in `config/atende-worker.env`. Without one, GitHub gives the
issues and pull requests of public repositories but not the security alerts, which show as not read. It only reads: it answers nobody unless you turn `replies` on.

## Backup and restore

`./vigia backup` keeps the databases, the apps' files, `vigia.conf`, `config/` and `state/`. **It holds
every secret of the stack**: copy it off the machine, encrypted.

On a new machine, clone this repository, copy the backup into `backups/` and run
`./vigia restore backups/<date>`. On a machine that already has the stack, `restore` asks first and
deletes nothing: each database is renamed to `<name>_before_<date>`, and the files go to
`state.before-<date>` and `config.before-<date>`. Delete them when you no longer need them.

## Upgrade

```sh
git pull          # brings versions tested together
./vigia upgrade
```

It makes a backup, changes the versions and runs the same checks as `up`. If they fail, it puts the
backup and the old versions back. A new major version of PostgreSQL is refused: restore a backup
on a new installation instead.

## What it protects, and what it doesn't

- Every password and key is made on this machine and kept in `state/`, readable only by you. None goes
  to the screen or to a command line.
- Each container gets only its own secrets, runs without privileges and with a read-only disk.
- The invitations service is the only app that can change the sign-in.
- `valida`'s scanner, which talks to the addresses it tests, holds one token, which only takes work and
  hands in results.
- `state/setup.pat` administers the sign-in, and `up`, `connect` and `upgrade` need it. Whoever can read
  `state/`, or may run Docker on this machine, controls the stack.
- One machine means no high availability. For Kubernetes, see each project's README.

## Development

See [AGENTS.md](AGENTS.md).

## License

[MIT](LICENSE)
