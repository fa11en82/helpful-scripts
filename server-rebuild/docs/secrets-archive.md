# secrets_archive.py: manual

[← server-rebuild](../README.md)

Keeps the **real secret files** of all your servers in one encrypted archive, stored in a **primary** place and up
to **two alternates**. When a server is rebuilt, the archive is fetched from the primary, or from the first
alternate that has it if the primary is down.

Examples of what goes in: SMB credentials files, Docker `.env` files, API tokens, webhook files, SSH host keys and
WireGuard configs. Snapshots blank all of these (see [snapshot.py](snapshot.md)); this archive is how you get them back.

- [What you need](#what-you-need)
- [Set it up](#set-it-up)
- [Commands](#commands)
- [Where the copies go](#where-the-copies-go)
- [Root-only files](#root-only-files)
- [Restoring](#restoring)
- [Schedule](#schedule)
- [Troubleshooting](#troubleshooting)
- [Remove it](#remove-it)

## What you need

- Python 3 and gpg (`sudo apt install gnupg`; Ubuntu already has it) on the machine that makes the archive.
- Python 3 on each server (it collects the files there).
- A `devices.conf` with your servers in it ([setup.py config](setup.md)).
- SSH key login from this machine to each server and to every remote copy location.

## Set it up

```
python3 secrets_archive.py setup        # or: python3 setup.py archive
```
It asks for your own information, one item at a time. Press Enter to keep the value in brackets.

1. **Passphrase.** This encrypts the archive, so choose 12 or more characters. It is saved in a file only you can
   read (`~/.config/server-rebuild/archive-passphrase`, mode 600) so the nightly run doesn't have to ask.
   **Also save it in your password manager.** Without it, no copy of the archive can be opened.
2. **Where to keep it.** One primary and up to two alternates. Each one is either:
   - a local folder, for example a NAS mount: `/mnt/nas/backups/secrets`
   - a folder on another machine: `user@address:path`, for example `admin@192.0.2.21:backups/secrets`

   For remote locations, use the IP address rather than an ssh alias, so that a freshly installed server can reach it
   too. Put at least one alternate **off-site** (a VPS, or a friend's server); the archive is encrypted, so that is safe.

   It then checks each location: it says if a remote one needs `ssh-copy-id`, or if a local one isn't mounted.

   It also asks how long to keep history (14 daily archives and 12 monthly ones by default) and for an optional
   webhook file. Failures are posted to that webhook (Discord or Slack style: a file holding just the URL).
3. **Which files, for each server.** It scans each server for likely secret files and shows what it found. These
   include `/etc/samba/credentials/*`, SSH host keys, `/etc/wireguard/*.conf`, `~/.config/*/token`, webhook files and
   `.env` files. Edit the list, or press Enter to take it. Globs are allowed. The Docker compose folder's `.env` is
   always included.

Everything is saved in `devices.conf` (the `[archive]` section, plus `secret_files` for each server), which is
git-ignored. Then test it:
```
python3 secrets_archive.py run
python3 secrets_archive.py list
```

## Commands

| Command | What it does |
|---|---|
| `setup` | Asks for your passphrase, locations and files (see above). Run it again to change anything. |
| `run` | Collects the files from every server, encrypts them, checks the result and copies it to every location |
| `list` | Fetches the newest archive (primary first, then the alternates) and lists the files inside it for each server |
| `restore SERVER` | Shows which of that server's files differ on this machine, then asks before writing them |
| `restore SERVER --dry-run` | Only shows them |
| `stage --install [PATHS]` | Run with sudo on a server: sets up a root job that copies root-only files for the archive ([below](#root-only-files)) |
| `stage --uninstall` | Removes that job |

All commands accept `--config FILE` to use a `devices.conf` from somewhere else.

**What `run` does, in order:**
1. For each server it reads the listed files over ssh (or locally) and packs them as `<server>/home/...` and
   `<server>/system/...`, plus an `INDEX.txt` that lists every file. Files that don't exist are skipped, and the
   output says so.
2. It encrypts the whole archive with gpg (AES256, your passphrase).
3. It **decrypts the new archive again and compares it** with the original. If they differ, nothing is replaced.
4. It saves the archive as `secrets-<date>.tar.gpg` in `history`, then deletes archives beyond the newest 14 daily
   ones and one per month for 12 months.
5. It mirrors `history` to the primary and each alternate. Folders are set to mode 700 and files to 600.
6. If anything failed, it prints the problem, posts it to your webhook and exits with code 1.

## Where the copies go

```
this machine (history) ──► primary          e.g. NAS mount            looked in 1st
                       ──► alternate 1      e.g. another server       looked in 2nd
                       ──► alternate 2      e.g. off-site VPS         looked in 3rd
```
`list`, `restore` and [recover.py](recover.md) all look in this order. They use the newest archive from the first
location that has one. Remote copies are fetched with scp into a private temporary folder, which is deleted as soon as
the archive has been decrypted. The contents are only ever decrypted in memory.

## Root-only files

Some files can only be read by root, such as `/etc/samba/credentials/*` and SSH host keys. `run` reads them in one
of two ways:

- **`sudo -n cat`**, if that server lets your user run sudo without a password, or
- **a stage folder**, filled by a small root cron job. Set it up once on that server:
  ```
  sudo python3 secrets_archive.py stage --install /etc/samba/credentials/* /etc/ssh/ssh_host_*_key
  sudo python3 secrets_archive.py stage --install --time 23:40 ...   # when it runs (before the archive)
  ```
  This installs `/usr/local/sbin/secrets-stage`, a path list `/etc/secrets-stage.list` and `/etc/cron.d/secrets-stage`.
  The job copies those files into `~/.cache/secrets-stage` (mode 700, owned by you) every day.

`setup` tells you which of your files need one of these. `run` reports any file it couldn't read.

## Restoring

When you rebuild with [recover.py](recover.md), its step 5 does this for you once the mounts are up. It asks for
the archive passphrase; press Enter to skip.

By hand, on the server being restored (with the kit and its `devices.conf` copied there):
```
python3 secrets_archive.py restore web1 --dry-run   # what would change
python3 secrets_archive.py restore web1             # asks, then writes
```
- Files under `home/` go into your home folder. Files under `system/` are written with sudo (mode 600; `.pub` files 644).
- A different file that is already there is kept as `<file>.before-restore`.
- Files that are already identical are not touched.

Without the kit, using gpg and tar directly:
```
gpg -d secrets-2026-01-31.tar.gpg | tar -t                          # list
gpg -d secrets-2026-01-31.tar.gpg | tar -x -O web1/system/etc/samba/credentials/nas | sudo install -m 600 /dev/stdin /etc/samba/credentials/nas
```

## Schedule

Run it nightly, after the stage jobs and the snapshot:
```
crontab -e
55 23 * * * cd ~/helpful-scripts/server-rebuild && python3 secrets_archive.py run >> secrets-archive.log 2>&1
```
`secrets-archive.log` is git-ignored.

## Troubleshooting

| Message | Fix |
|---|---|
| `gpg isn't installed` | `sudo apt install gnupg` |
| `no primary location set` | Run `secrets_archive.py setup` |
| `no passphrase file at …` (from cron) | Run `setup`, or create the file yourself with mode 600 |
| `<server>: can't read /etc/…` | That file is root-only: see [Root-only files](#root-only-files) |
| `<server>: Permission denied (publickey…)` | `ssh-copy-id <server>` from this machine |
| `copy to alternate N …: rsync 255` | That machine is down or needs key login (`ssh-copy-id user@address`); the other copies were still made |
| `no archive there (not mounted?)` when restoring | Normal when the primary is down: it goes on to the alternates |
| `couldn't decrypt` | Wrong passphrase. Old archives keep the passphrase they were made with |

## Remove it

```
crontab -e                                            # delete the secrets_archive.py line
sudo python3 secrets_archive.py stage --uninstall     # on each server where you installed it
```
Delete the `[archive]` section and the `secret_files` lines from `devices.conf`, and the archive folders if you
don't want to keep them.
