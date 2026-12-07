# server-rebuild

Keep a copy of how each of your Ubuntu servers is set up, and rebuild any of them from it on new hardware, step by
step. Works for one server or many. Plain Python 3, no extra packages (tested on Ubuntu 26.04, works on 24.04).

| Tool | What it does | Instructions |
|---|---|---|
| [setup.py](setup.py) | Asks for your servers' details and stores your logins and secrets in an encrypted vault | [setup](docs/setup.md) |
| [snapshot.py](snapshot.py) | Copies each server's setup (secrets blanked on the server) into a snapshot folder, nightly | [snapshot](docs/snapshot.md) |
| [recover.py](recover.py) | Rebuilds one or more servers from their snapshots, filling secrets from the vault | [recover](docs/recover.md) |
| [healthcheck.py](healthcheck.py) | Checks network and system health; suggests fixes for anything that could run better | [health check](docs/healthcheck.md) |

Helpers: [collect.py](collect.py) runs on each server during a snapshot. [devices.py](devices.py) and
[vault.py](vault.py) read the config and the vault. [devices.conf.example](devices.conf.example) explains every option.

## Quick start

```
git clone https://github.com/fa11en82/helpful-scripts.git
cd helpful-scripts/server-rebuild
python3 setup.py                         # your servers, first snapshots, your secrets
python3 healthcheck.py --all             # how they're doing
```
Then schedule `snapshot.py` nightly ([how](docs/snapshot.md#history-and-schedule)). When a server dies:
`python3 recover.py --remote <server>` ([how](docs/recover.md)).

`devices.conf`, `secrets.gpg` and `snapshots/` are git-ignored, so your own details can't be committed here.
