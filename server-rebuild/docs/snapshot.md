# snapshot.py: keep a copy of each server's setup

[← server-rebuild](../README.md)

Copies the setup of one, some or all servers in `devices.conf` into `<snapshots>/<server>/`.

```
python3 snapshot.py                 # every server
python3 snapshot.py web1 db1        # only these
python3 snapshot.py --config x.conf # another config file
```

It runs [collect.py](../collect.py) on each server, over ssh or locally. That needs no sudo, apart from an optional
`sudo -n` to read the root crontab.

## What a snapshot holds

| In the snapshot | From the server | Put back by [recover.py](recover.md) step |
|---|---|---|
| `system/etc/fstab`, `hosts` | mounts (passwords blanked), names | 3, 4 |
| `system/etc/sysctl.d`, `modules-load.d`, `apt/` (sources + keyrings), `ssh/sshd_config.d`, `systemd/timesyncd.conf`, `resolved.conf.d`, `docker/daemon.json`, `default/grub`, `udev/rules.d`, `/usr/local/bin` + `sbin` | system settings and your own scripts | 5 |
| `system/etc/systemd/system/` | your own services, timers and drop-ins | 6 |
| `system/etc/samba/smb.conf`, `exports` | Samba and NFS sharing | 7 |
| `home/` | the files and folders in `home_paths` | 8 |
| `compose/` | your Docker compose folder: compose files, `.env`, small configs | 9 |
| `system/info/` | crontab, root crontab (where `sudo -n` works), installed packages, snaps, enabled services, network and Docker summary | 2, 5, 10 |

## Secrets

These are blanked **on the server, before anything leaves it**:
- values of keys that look like passwords, tokens, API keys or webhooks (also inside `Environment="..."` lines)
- passwords in URLs
- notification URLs
- private keys

Files named like secrets (`credentials`, `*.key`, `token`, …) are left out completely.
Store the real values with [setup.py secrets](setup.md).

App data (databases, media) isn't part of a snapshot: back it up separately. [recover.py](recover.md) can put those
backups back. **Keep snapshots private**, and look through the first one before you push it anywhere.

## History and schedule

Make the snapshots folder a **private** git repo (`git init`, add a remote, set `git_push = yes`): each run commits
what changed. Run it nightly:
```
crontab -e
30 23 * * * cd ~/helpful-scripts/server-rebuild && python3 snapshot.py >> snapshot.log 2>&1
```
It exits with code 1 if any server failed.
