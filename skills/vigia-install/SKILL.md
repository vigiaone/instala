---
name: vigia-install
description: Installs the whole Vigia stack (central panel, sign-in, monitora, rastreia, atualiza, registra and, if wanted, fareja, inspeciona, valida, atende) on one machine with Docker, using this repository's ./vigia command - asks what is needed, shows the plan, gets the ok, runs it and checks the result. Also for adding or removing a module, upgrading, backing up or restoring that installation. Use when someone asks to "install Vigia", "set up the Vigia stack", "add a module to Vigia", "upgrade Vigia" or "restore the Vigia backup".
license: MIT
---

# Install Vigia

You run the same commands a person would (`README.md`), in this repository, on the machine that will
hold the stack. Speak the person's language.

## Rules that hold in every step

- **You never see a secret.** Don't open `state/`, `backups/`, `monitora/worker.env` or `config/*.env`.
  The person types the mail password, alone, in their own terminal: `./vigia smtp-password`. Their first
  password is in `state/first-sign-in.txt`: tell them the path, don't read it.
- **Ask before changing.** `check` and `status` only look. `up`, `restart`, `connect`, `upgrade` and
  `restore` change the machine: say what will change and get the ok first.
- **Never** delete a volume, a database or a `*.before-*` directory, and never open a port or
  change DNS on your own: say what is needed and let the person do it or ask you to.
- **Stop on surprise.** Show the message, say what you think it is, and ask.

## 1. Look

Is there a `state/compose.env`? Then there is an installation: go to "Later". Otherwise only read:
`uname -sr`, `docker version`, `docker compose version`, `free -m`, `df -h .`, `ss -ltn`.

## 2. Ask

One message, with your suggestion for each:

1. The domain. Each panel gets a name under it (`vigia.`, `login.`, `monitora.`...), so one wildcard
   DNS record is enough. It can't change later.
2. Can the internet reach ports 80 and 443 of this machine? If not, `TLS=internal`, and every browser
   has to trust the certificate authority in `state/ca/`.
3. Their e-mail and name (first administrator), and the organization's name and short name.
4. Which modules. Suggest the four main ones, and each additional one only if they have what it looks
   after: `fareja` (a GitLab or Forgejo of theirs), `inspeciona` (a Kubernetes cluster), `valida` (web
   addresses of theirs to test; needs 4 GB of memory), `atende` (mirrors of their repositories).
5. Language and time zone.
6. The mail account that sends invitations: server, port, user, sender. It can wait.

## 3. Plan, and the ok

Write `vigia.conf` (from `vigia.conf.example`), and show it. If there is an `SMTP_USER`, ask the person to
run `./vigia smtp-password`. Run `./vigia check` and show what failed or warned, with how to solve it.
Then say what `up` will do, in a few lines: containers, ports 80 and 443, the two lines in the crontab
(with `monitora`), about how much disk. Ask for the ok.

## 4. Install

Run `./vigia up`. The first run downloads the images, and `rastreia` reads public sources for some
minutes. It ends with a list of checks: all must say `ok`. If it stops, fix the cause and run it again;
it is safe.

Then the person opens the central panel's address with the password of `state/first-sign-in.txt`,
chooses another, sets up the second factor and deletes the file.

## 5. Make it theirs

Offer, one at a time, editing `config/<module>/<module>.yaml` and running `./vigia restart` after:

- `monitora`: which machines to measure (`hosts`), and where alerts go.
- `rastreia`: the products they run.
- `atualiza`: what to watch, and the machines or repository to read.
- `fareja`: the forges, and a read-only token for each.
- `inspeciona`: the collector in the cluster (README > The additional modules). Its token is printed by the
  command that makes it, so the person runs that one.
- `valida`: the domains that may be tested. Ask, for each, whether it is theirs or they have
  permission: without a clear yes it does not go in.
- `atende`: the forges and the repositories.

Secrets for these go in `config/<service>.env` (README > Settings), written by the person.

Finish with: a backup (`./vigia backup`) and where to keep a copy, encrypted; and the next step, the
[agente](https://gitlab.gutocarvalho.net/open/vigia/agente) repository, which prepares an agent to work
with Vigia every day through the API.

## Later

- Add or remove a module: `MODULES` in `vigia.conf`, then `./vigia up`.
- Upgrade: `git pull`, show `git log` and the changes in `versions`, get the ok, `./vigia upgrade`.
- Something wrong: `./vigia status`, then `./vigia logs <service>`, then `./vigia connect` if a sign-in
  or a token is refused.
- Restore: confirm which backup and that what is running will be replaced, then
  `./vigia restore backups/<date>`. It asks for a "yes" at the terminal: the person types it.
