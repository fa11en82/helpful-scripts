# recover.py: rebuild a server from its snapshot

[← server-rebuild](../README.md)

## Rebuild

1. Install Ubuntu Server on the new hardware with **the same hostname and user** as before, and turn on OpenSSH.
2. From the snapshot machine, set up key login: `ssh-copy-id user@new-address`. Update `ssh =` in `devices.conf` if
   the address changed.
3. Run it:
   ```
   python3 recover.py --remote server2               # one server
   python3 recover.py --remote nas-client1 web1      # several, one after the other, in their `order`
   python3 recover.py --remote server2 --dry-run     # first see what it would do
   ```
   This copies the kit and that server's snapshot to `~/server-rebuild` on it and runs the steps there. You answer
   its questions in your terminal.

Or run it on the server itself, with the kit and its snapshot copied over:
`python3 recover.py --snapshots <folder>`.

Other options:
- `--list`: the steps, and which are done
- `--only N`: run one step again
- `--from N`: continue from a step
- `--device NAME`: if the hostname isn't set yet
- `--secrets FILE`: a vault somewhere other than next to the script

## Steps

| # | Step |
|---|---|
| 1 | checks hostname, user, IP address (a new network card needs a new DHCP reservation in your router) |
| 2 | updates everything, reinstalls the old server's packages and snaps, installs Docker if it had it |
| 3 | adds the old server's names to `/etc/hosts` |
| 4 | adds its mounts to `/etc/fstab` (SMB logins from the vault or asked; skips disks that aren't attached), mounts and checks them |
| 5 | system settings: sysctl (kernel/TCP tuning), modules, extra apt sources and their packages, ssh config (only if `sshd -t` passes), time sync, DNS, Docker daemon, GRUB, udev, `/usr/local` scripts, root crontab |
| 6 | your systemd services: puts them back and enables the ones that were enabled |
| 7 | Samba (password from the vault or asked) and NFS exports |
| 8 | your home files |
| 9 | Docker: compose folder and `.env` (keeps a real `.env` already there), restores app-data backups if `appdata_backups` is set, then `docker compose pull` + `up -d` |
| 10 | your crontab |
| 11 | [health check](healthcheck.md): its problems and suggestions go into the closing list |

## Secrets

If there's a `secrets.gpg` (from [setup.py secrets](setup.md)), it asks for its passphrase once and fills in every
blanked value, SMB login and Samba password. `--remote` copies the encrypted file over for the run and deletes it
afterwards.

Anything not in the vault is asked for when its file is put back. Press Enter to skip it: it stays `REDACTED` and is
listed at the end.

## Safe to re-run

- Every step checks what's already there, so you can run it again.
- If a step fails, it stops and says how to continue (`--from N`).
- Files it replaces are kept as `*.before-recover`.
- It doesn't ask again for secrets already filled in.
