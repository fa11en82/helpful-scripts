# recover.py: manual

[← server-rebuild](../README.md)

Rebuilds one or more servers on new or reinstalled hardware from their [snapshots](snapshot.md), step by step. It
fills in secrets from the [vault](setup.md) and the [secrets archive](secrets-archive.md).

- [What you need](#what-you-need)
- [Rebuild a server](#rebuild-a-server)
- [Options](#options)
- [The steps](#the-steps)
- [Secrets](#secrets)
- [Safe to re-run](#safe-to-re-run)
- [Troubleshooting](#troubleshooting)

## What you need

- A snapshot of the server (`<snapshots>/<server>/`), made by [snapshot.py](snapshot.md) before it died.
- Ubuntu Server freshly installed on the new hardware, with **the same hostname and user** as before and OpenSSH turned
  on. 26.04 is tested; 24.04 works.
- Your sudo password for that server. Each step asks for it if needed.
- Optional: `secrets.gpg` ([setup.py secrets](setup.md)) and an `[archive]` set up ([secrets_archive.py](secrets-archive.md)),
  with their passphrases.

## Rebuild a server

1. Install Ubuntu (see above).
2. On the machine that holds the snapshots, set up key login to the new server:
   ```
   ssh-copy-id user@new-address
   ```
   If the address changed, update `ssh =` for that server in `devices.conf`.
3. See what it would do. This changes nothing:
   ```
   python3 recover.py --remote server2 --dry-run
   ```
4. Run it:
   ```
   python3 recover.py --remote server2               # one server
   python3 recover.py --remote nas-client1 web1      # several, one after the other, in their `order`
   ```
   This copies the kit and that server's snapshot to `~/server-rebuild` on the server, runs the steps there, and you
   answer its questions in your own terminal. Afterwards the copied vault is deleted.
5. Read the closing list. It shows what still needs you: secrets that were skipped, disks that weren't attached, and
   the health check's suggestions.

**On the server itself instead:** copy the `server-rebuild` folder and the server's snapshot over, then run:
```
python3 recover.py --snapshots ~/snapshots              # finds <hostname> inside it
python3 recover.py --snapshots ~/snapshots --device web1 # if the hostname isn't set yet
```

## Options

| Option | What it does |
|---|---|
| `--remote SERVER [SERVER …]` | Rebuild these servers over ssh from this machine (several are done in their `order`) |
| `--dry-run` | Show what each step would do; change nothing |
| `--list` | List the steps and which of them are already done |
| `--only N` | Run step N only, even if it was done before |
| `--from N` | Start at step N (after a failed step, or to skip ahead) |
| `--device NAME` | The server's name, if the hostname isn't set yet (default: this machine's hostname) |
| `--snapshots FOLDER` | Where the snapshots are (default: `snapshots` in `devices.conf`) |
| `--config FILE` | Another `devices.conf` (default: next to the script) |
| `--secrets FILE` | A vault somewhere other than `secrets.gpg` next to the script |

## The steps

| # | Step | What it does |
|---|---|---|
| 1 | Check this machine | Hostname, user and IP address. A new network card needs a new DHCP reservation in your router |
| 2 | Updates and packages | Updates everything, reinstalls the old server's packages and snaps, and installs Docker if it had it |
| 3 | Names | Adds the old server's entries to `/etc/hosts` |
| 4 | Mounts | Adds its mounts to `/etc/fstab`, with SMB logins from the vault or asked for. Skips disks that aren't attached, then mounts and checks the rest |
| 5 | Secret files | Restores this server's files from the newest [secrets archive](secrets-archive.md): primary first, then the alternates. Skipped if no archive is set up |
| 6 | System settings | sysctl (kernel and TCP tuning), modules, extra apt sources and their packages, ssh config (only if `sshd -t` passes), time sync, DNS, Docker daemon, GRUB, udev, `/usr/local` scripts, root crontab |
| 7 | Services | Puts your own systemd services and timers back, and enables the ones that were enabled |
| 8 | Sharing | Samba (password from the vault or asked for) and NFS exports |
| 9 | Home files | Your `home_paths` |
| 10 | Docker | The compose folder and `.env` (a real `.env` already there is kept). Restores app-data backups if `appdata_backups` is set, then runs `docker compose pull` and `up -d` |
| 11 | Cron jobs | Your crontab |
| 12 | Health check | Runs [healthcheck.py](healthcheck.md); its problems and suggestions go into the closing list |

## Secrets

- **Vault** (`secrets.gpg`): asks for its passphrase once, then fills in every blanked value, SMB login and Samba
  password. `--remote` copies the encrypted file over for the run and deletes it afterwards.
- **Secrets archive** (step 5): asks for the archive passphrase (Enter skips it). It finds the newest archive in the
  primary location, or else in alternate 1, then alternate 2, and restores this server's real secret files.
- Anything still missing is asked for when its file is put back. Press Enter to skip it: the value stays `REDACTED`
  and is listed at the end.

## Safe to re-run

- Every step checks what's already there, so you can run it again.
- If a step fails, it stops and tells you how to continue (`--from N`).
- Files it replaces are kept as `*.before-recover`. The secrets archive keeps them as `*.before-restore`.
- It doesn't ask again for secrets that are already filled in.

## Troubleshooting

| Problem | Fix |
|---|---|
| `no snapshot for 'x'` | Wrong name or folder: pass `--device` and/or `--snapshots` |
| `--remote`: `Permission denied` | `ssh-copy-id user@address`, and check `ssh =` in `devices.conf` |
| Step 1 says the IP address changed | Update the DHCP reservation in your router (new network card), or `ssh =` in `devices.conf` |
| Step 4: a mount fails | The NAS is down or the SMB login is wrong. Fix it and run `--only 4`. Step 5 then still looks in the alternates |
| Step 6: ssh config skipped | `sshd -t` failed with the old config. Look at `system/etc/ssh/sshd_config.d` in the snapshot |
| Step 10: containers don't start | `docker compose logs` in the compose folder. Often a `.env` value was skipped (`REDACTED`) |
| Interrupted | Run `--list` to see what's done, then `--from N` |
