# server-rebuild

Keep a copy of how each of your Ubuntu servers is set up, and rebuild any of them from it, step by step, on fresh
hardware. Works for one server or many. Plain Python 3, no extra packages (tested on Ubuntu 26.04, works on 24.04).

| File | What it does |
|---|---|
| [setup.py](setup.py) | **Fill in everything specific to your systems**: builds `devices.conf` by asking (and looking at each server), then stores your logins and secrets in an encrypted vault so a rebuild doesn't stop to ask |
| [snapshot.py](snapshot.py) | Takes a snapshot of one, some or all servers (over ssh) into `<snapshots>/<server>/`. Run it nightly from cron |
| [collect.py](collect.py) | What `snapshot.py` runs on each server: copies its setup and **blanks secrets before anything leaves it** |
| [recover.py](recover.py) | Rebuilds a server from its snapshot, step by step; asks for blanked secrets as it goes; can do several servers in a row |
| [healthcheck.py](healthcheck.py) | Checks a server (or all of them) runs as well as it should; lists problems and **suggestions** with the fix for each |
| [devices.conf.example](devices.conf.example) | Your servers and what to keep for each: copy to `devices.conf` |
| [devices.py](devices.py), [vault.py](vault.py) | Read `devices.conf` and the secrets vault (used by the others) |

## What a snapshot holds

| In the snapshot | From the server | Restored by recover.py step |
|---|---|---|
| `system/etc/fstab`, `hosts` | mounts (passwords blanked), names | 3, 4 |
| `system/etc/sysctl.d`, `modules-load.d`, `apt/` (sources + keyrings), `ssh/sshd_config.d`, `systemd/timesyncd.conf`, `resolved.conf.d`, `docker/daemon.json`, `default/grub`, `udev/rules.d`, `/usr/local/bin` + `sbin` | system settings and your own scripts | 5 |
| `system/etc/systemd/system/` | your own services, timers and drop-ins | 6 |
| `system/etc/samba/smb.conf`, `exports` | Samba and NFS sharing | 7 |
| `home/` | the files and folders you list in `home_paths` | 8 |
| `compose/` | your Docker compose folder: compose files, `.env` (secret values blanked), small configs | 9 |
| `system/info/` | crontab, root crontab (only where `sudo -n` works), manually installed packages, snaps, enabled services, network and Docker summary | 2, 5, 10 |

**Secrets**: values of anything that looks like a password, token, API key, webhook or private key are replaced with
`REDACTED` on the server itself; files named like secrets (`credentials`, `*.key`, `token`, …) and SMB credentials
files are left out. App data (databases, media) is not part of a snapshot: back it up separately; `recover.py` can put
those backups back (see `appdata_backups`). Still, **keep snapshots in a private place** (a private git repo is ideal)
and look through the first one before you push it anywhere.

## Set up (once)

On the machine that will hold the snapshots:
```
git clone https://github.com/fa11en82/helpful-scripts.git
cd helpful-scripts/server-rebuild
python3 setup.py                     # asks about your servers, takes the first snapshots, then asks for your secrets
```
`setup.py` walks you through it:
1. **Your servers** (`setup.py config`): name, how to reach each one (it tests SSH and offers to set up key login),
   then it looks at the server and suggests the rest: its Docker compose folder, which home folders to keep (with
   their sizes), where app data lives, its link speed, and the NAS/servers it mounts from (to ping in the health
   check). Press Enter to take a suggestion. It writes `devices.conf` (or edit it by hand: every option is explained
   in [devices.conf.example](devices.conf.example)).
2. **First snapshot** of every server (`python3 snapshot.py`).
3. **Your secrets** (`setup.py secrets`): it goes through every value the snapshots blanked (passwords, API keys,
   tokens, webhooks, showing the line each is on), every SMB login your mounts need, and the Samba passwords, and
   asks you for each (hidden; Enter skips). They're saved in `secrets.gpg`: **encrypted** (gpg AES256) with a
   passphrase you choose, and only ever decrypted in memory. Keep the passphrase in your password manager.
   Run it again after a snapshot picks up something new: it only asks for what's missing (`--all` to change
   stored ones). `python3 setup.py status` lists what's still missing per server (names, never values).

Keep a copy of `secrets.gpg` somewhere off the machine (it's useless without the passphrase), e.g. next to your
other backups: if that machine dies, it's what lets you rebuild the rest without hunting for passwords.
For a history of every change, make the snapshots folder a **private** git repo (`git init`, add a remote, set
`git_push = yes`): each run commits what changed. Then run it nightly:
```
crontab -e
30 23 * * * cd ~/helpful-scripts/server-rebuild && python3 snapshot.py >> snapshot.log 2>&1
```
`devices.conf`, `secrets.gpg` and anything named `snapshots/` are in `.gitignore`, so they can't end up in this repo by accident.

## Rebuild a server

1. Install Ubuntu Server on the new hardware with **the same hostname and user** as before, and turn on OpenSSH.
2. From the snapshot machine, set up key login to it: `ssh-copy-id user@new-address` (update `ssh =` in `devices.conf` if the address changed).
3. Rebuild it:
   ```
   python3 recover.py --remote server2               # one server
   python3 recover.py --remote nas-client1 web1      # several, one after the other, in their `order`
   python3 recover.py --remote server2 --dry-run     # first see what it would do
   ```
   This copies the kit and that server's snapshot to `~/server-rebuild` on it and runs the steps there; you answer
   its questions (sudo password, blanked secrets, Samba password, "start Docker?") in your terminal.

   Or on the server itself, with the kit and its snapshot copied over: `python3 recover.py --snapshots <folder>`.

The steps (`python3 recover.py --list` shows them and which are done):

| # | Step |
|---|---|
| 1 | checks hostname, user, IP address (tells you to update the router's DHCP reservation for a new network card) |
| 2 | updates everything, reinstalls the old server's packages and snaps, installs Docker if it had it |
| 3 | adds the old server's names to `/etc/hosts` |
| 4 | adds its mounts to `/etc/fstab` (asks for SMB logins; skips local disks that aren't attached), mounts and checks them |
| 5 | system settings: sysctl (kernel/TCP tuning), kernel modules, extra apt sources (then their packages), ssh config (only if `sshd -t` passes), time sync, DNS, Docker daemon, GRUB, udev, `/usr/local` scripts, root crontab |
| 6 | your systemd services: puts them back and enables the ones that were enabled |
| 7 | Samba (offers to set your Samba password) and NFS exports |
| 8 | your home files |
| 9 | Docker: compose folder and `.env` (keeps a real `.env` already there), restores app-data backups if you set `appdata_backups`, then `docker compose pull` + `up -d` |
| 10 | your crontab |
| 11 | **health check** (below): its problems and suggestions go into the closing list |

If there's a `secrets.gpg` (from `setup.py secrets`), recover.py asks for its passphrase once and fills in every
blanked value, SMB login and Samba password from it (`--remote` copies the encrypted file over for the run and
deletes it afterwards). Anything not in the vault is asked for when its file is put back (hidden); press Enter to
skip: it stays `REDACTED` and is listed at the end. Files that are replaced are kept as `*.before-recover`.
Every step checks what's already there, so you can run it again; if one fails it stops and says how to continue
(`--from N`). Re-running doesn't ask again for secrets you already filled in.

## Health check

```
python3 healthcheck.py                   # this server
python3 healthcheck.py --all             # every server in devices.conf
python3 healthcheck.py --all --quiet     # only what needs attention
```
It checks, without changing anything or needing sudo:
- **network**: link speed against `link_speed` (a slow link usually means a bad cable or a 10/100 switch port, and it
  tells you which), link drops, cable errors, receive-buffer overflows, NIC hangs and NFS/SMB timeouts in the kernel
  log, ping loss and latency to the router, your `ping` hosts and the internet, DNS, every network mount (mounted,
  readable within 5 s, NFS mounted `hard`, SMB 3.x), and that your `/etc/sysctl.d` settings are active
- **system**: clock in sync, failed services, stopped/unhealthy/crash-looping containers, disks filling up, a restart
  waiting, a newer kernel installed than running

`✗`/`!` are problems (exit code 1), `→` are suggestions for running better, each with the command that fixes it.
`--json` prints one line per server, handy for your own weekly report or alert, e.g. from cron after a scheduled
restart:
```
40 2 * * 5 cd ~/helpful-scripts/server-rebuild && python3 healthcheck.py --all --quiet > health.txt || mail -s "health" you@example.com < health.txt
```
