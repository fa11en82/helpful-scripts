# snapshot.py: manual

[← server-rebuild](../README.md)

Copies the setup of one, some or all of your servers into `<snapshots>/<server>/`, with secrets blanked **on the
server before anything leaves it**. [recover.py](recover.md) rebuilds a server from this copy.

- [What you need](#what-you-need)
- [Use](#use)
- [What a snapshot holds](#what-a-snapshot-holds)
- [Secrets](#secrets)
- [History and schedule](#history-and-schedule)
- [Troubleshooting](#troubleshooting)

## What you need

- Python 3 on this machine and on every server.
- SSH key login from this machine to each server ([setup.py config](setup.md) offers to set it up).
- A `devices.conf` (from `setup.py config`, or copy [devices.conf.example](../devices.conf.example)).
- No sudo. The root crontab is read only if passwordless `sudo -n` works.

## Use

```
python3 snapshot.py                   # every server in devices.conf
python3 snapshot.py web1 db1          # only these
python3 snapshot.py --config x.conf   # another config file
```
For each server it runs [collect.py](../collect.py) there, over ssh or locally, and replaces that server's folder with
the result. It prints one line per server and exits with code 1 if any server failed. The others are still saved.

## What a snapshot holds

| In the snapshot | From the server | Put back by [recover.py](recover.md) step |
|---|---|---|
| `system/etc/fstab`, `hosts` | mounts (passwords blanked), names | 3, 4 |
| `system/etc/sysctl.d`, `modules-load.d`, `apt/` (sources and keyrings), `ssh/sshd_config.d`, `systemd/timesyncd.conf`, `resolved.conf.d`, `docker/daemon.json`, `default/grub`, `udev/rules.d`, `/usr/local/bin` and `sbin` | system settings and your own scripts | 6 |
| `system/etc/systemd/system/` | your own services, timers and drop-ins | 7 |
| `system/etc/samba/smb.conf`, `exports` | Samba and NFS sharing | 8 |
| `home/` | the files and folders in `home_paths` | 9 |
| `compose/` | your Docker compose folder: compose files, `.env` (blanked), small configs | 10 |
| `system/info/` | crontab, root crontab (where `sudo -n` works), installed packages, snaps, enabled services, network and Docker summary | 2, 6, 11 |

What decides what's included, per server in `devices.conf`: `home_paths` and `compose_dir`. Every option is explained
in [devices.conf.example](../devices.conf.example).

**Not included:** app data such as databases and media. Back that up separately; recover.py can put those backups
back (`appdata_backups`).

## Secrets

These are blanked to `REDACTED` on the server:
- values of keys that look like passwords, tokens, API keys or webhooks, including inside `Environment="..."` lines
- passwords inside URLs
- notification URLs
- private keys

Files named like secrets (`credentials`, `*.key`, `token`, and so on) are left out completely.

Getting the real values back:
- **Blanked values, SMB logins and Samba passwords:** store them once with [setup.py secrets](setup.md).
- **Secret files:** keep them in the [secrets archive](secrets-archive.md).

**Keep snapshots private**, and look through the first one before you push it anywhere.

## History and schedule

Make the snapshots folder a **private** git repo (`git init`, add a remote, set `git_push = yes`). Each run then
commits what changed, so you can see what was different before a problem started (`git log -p`).

Run it nightly:
```
crontab -e
30 23 * * * cd ~/helpful-scripts/server-rebuild && python3 snapshot.py >> snapshot.log 2>&1
```
`snapshot.log` is git-ignored.

## Troubleshooting

| Problem | Fix |
|---|---|
| `<server>: Permission denied (publickey…)` | `ssh-copy-id <ssh value>` from this machine |
| `<server>: python3: not found` | `sudo apt install python3` on that server |
| A file you need is missing from the snapshot | Add it to `home_paths`. If it's a secret file, add it to the [secrets archive](secrets-archive.md) instead |
| `REDACTED` in something that isn't a secret | Rename the key or move the value. The blanking errs on the safe side |
| Push fails | Check the remote and your git credentials in the snapshots folder; the snapshot itself is still saved |
