# setup.py: fill in your systems' details and secrets

[← server-rebuild](../README.md)

Asks you for everything that's specific to your servers, so snapshots and rebuilds run without stopping.

```
python3 setup.py                  # everything still missing: config, first snapshots, secrets
python3 setup.py config           # create or update devices.conf
python3 setup.py secrets          # store blanked values, SMB logins, Samba passwords
python3 setup.py secrets web1     # only for these servers
python3 setup.py secrets --all    # ask again for values already stored
python3 setup.py status           # what's still missing per server (names only, never values)
```

## 1. Your servers (`config`)

For each server it asks its name (its hostname) and how to reach it: `local`, an ssh alias, or `user@address`.
It tests SSH and offers to set up key login (`ssh-copy-id`). Then it looks at the server and suggests:

- its Docker compose folder
- which home folders and files to keep, with their sizes (keep big data out: back that up separately)
- where its apps keep their data (from the compose file's volumes)
- its link speed, and the NAS/servers it mounts from (for the [health check](healthcheck.md))
- its rebuild order

Press Enter to take a suggestion. The answers go into `devices.conf`. You can also edit that file by hand: every
option is explained in [devices.conf.example](../devices.conf.example).

## 2. Your secrets (`secrets`)

Snapshots replace secrets with `REDACTED` (see [snapshot.py](snapshot.md)). This goes through each one and asks for
the real value, showing the line it's on. Then it asks for the SMB logins your mounts need and the Samba passwords.
Input is hidden; press Enter to skip one.

Everything is saved in `secrets.gpg`:
- **encrypted** with gpg (AES256) and a passphrase you choose
- only ever decrypted in memory
- git-ignored, like `devices.conf`

Keep the passphrase in your password manager: without it the vault can't be opened.
Keep a copy of `secrets.gpg` off the machine, next to your other backups. It's useless without the passphrase, and
it's what lets you rebuild everything else without hunting for passwords.

Run `setup.py secrets` again after a snapshot picks up something new: it only asks for what's missing. A stored value
is matched by its file and line, so if that line changes it's asked for again.

## Needs

Python 3 and gpg (`sudo apt install gnupg`, already on Ubuntu).
