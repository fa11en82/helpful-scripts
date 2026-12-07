# server-rebuild

Keep a copy of how each of your Ubuntu servers is set up, and rebuild any of them from it on new hardware, step by
step. Works for one server or many. Plain Python 3, no extra packages (tested on Ubuntu 26.04, works on 24.04).

| Tool | What it does | Manual |
|---|---|---|
| [setup.py](setup.py) | Asks for your servers' details and stores your logins and secrets in an encrypted vault | [setup manual](docs/setup.md) |
| [snapshot.py](snapshot.py) | Copies each server's setup (secrets blanked on the server) into a snapshot folder, nightly | [snapshot manual](docs/snapshot.md) |
| [recover.py](recover.py) | Rebuilds one or more servers from their snapshots, filling secrets from the vault | [recover manual](docs/recover.md) |
| [healthcheck.py](healthcheck.py) | Checks network and system health; suggests fixes for anything that could run better | [health check manual](docs/healthcheck.md) |
| [secrets_archive.py](secrets_archive.py) | Keeps your servers' real secret files in one encrypted archive, copied to a primary and up to 2 alternate places (restores look there in that order) | [secrets archive manual](docs/secrets-archive.md) |

Helpers: [collect.py](collect.py) runs on each server during a snapshot. [devices.py](devices.py) and
[vault.py](vault.py) read the config and the vault. [devices.conf.example](devices.conf.example) explains every option.

## Quick start

```
git clone https://github.com/fa11en82/helpful-scripts.git
cd helpful-scripts/server-rebuild
python3 setup.py                         # your servers, first snapshots, your secrets, the secrets archive
python3 healthcheck.py --all             # how they're doing
```
Then schedule `snapshot.py` and `secrets_archive.py run` nightly ([how](docs/snapshot.md#history-and-schedule), [how](docs/secrets-archive.md#schedule)). When a server dies:
`python3 recover.py --remote <server>` ([how](docs/recover.md)).

Every command on one page: [COMMANDS.md](../COMMANDS.md#server-rebuild).

`devices.conf`, `secrets.gpg`, `snapshots/` and the logs are git-ignored, so your own details can't be committed here.
