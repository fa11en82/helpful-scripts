# setup.py: manual

[← server-rebuild](../README.md)

Asks you for everything that is specific to your own servers, so that snapshots and rebuilds then run without
stopping. This covers your servers and how to reach them, your secrets, and your secrets archive. Nothing personal is
built in: you type it in.

- [What you need](#what-you-need)
- [Commands](#commands)
- [1. Your servers](#1-your-servers-config)
- [2. Your secrets](#2-your-secrets-secrets)
- [3. Your secrets archive](#3-your-secrets-archive-archive)
- [What is stored where](#what-is-stored-where)
- [Troubleshooting](#troubleshooting)

## What you need

- Python 3 and gpg (`sudo apt install gnupg`; Ubuntu already has it).
- The servers switched on and reachable over SSH.

## Commands

```
python3 setup.py                  # everything still missing: config, first snapshots, secrets, archive
python3 setup.py config           # create or update devices.conf
python3 setup.py secrets          # store blanked values, SMB logins, Samba passwords
python3 setup.py secrets web1     # only for these servers
python3 setup.py secrets --all    # ask again for values already stored
python3 setup.py archive          # secrets archive: passphrase, primary + alternate locations, files
python3 setup.py status           # what's still missing per server (names only, never values)
```
Press Enter to take a suggestion shown in brackets. Anything you type that is secret is hidden.

## 1. Your servers (`config`)

For each server it asks:
- its **name**, which is its hostname
- **how to reach it**: `local`, an ssh alias, or `user@address`

It tests SSH and offers to set up key login (`ssh-copy-id`). Then it looks at the server and suggests:
- its Docker compose folder
- which home folders and files to keep, with their sizes (keep big data out; back that up separately)
- where its apps keep their data (from the compose file's volumes)
- its link speed, and the NAS or servers it mounts from (for the [health check](healthcheck.md))
- its rebuild order

The answers go into `devices.conf`. You can also edit that file by hand: every option is explained in
[devices.conf.example](../devices.conf.example).

## 2. Your secrets (`secrets`)

Snapshots replace secrets with `REDACTED` (see [snapshot.py](snapshot.md)).

1. It goes through each blanked value and shows the line it's on. Type the real value, or press Enter to skip it.
2. It asks for the SMB logins your mounts need.
3. It asks for the Samba passwords.

Everything is saved in `secrets.gpg`:
- **encrypted** with gpg (AES256) and a passphrase you choose
- only ever decrypted in memory
- git-ignored, like `devices.conf`

Run `setup.py secrets` again after a snapshot picks up something new: it only asks for what's missing. A stored value
is matched by its file and line, so if that line changes it is asked for again.

## 3. Your secrets archive (`archive`)

This runs [secrets_archive.py setup](secrets-archive.md#set-it-up). It asks for:
1. the archive passphrase
2. a **primary** location and up to two **alternates**: local folders or `user@address:path`, ideally one off-site
3. which secret files to keep from each server. It scans each server and suggests a list

The plain `python3 setup.py` offers this step if no archive is set up yet.

## What is stored where

| File | Holds | Keep a copy |
|---|---|---|
| `devices.conf` | your servers, settings and archive locations (no secrets) | in your snapshots repo or other backups |
| `secrets.gpg` | blanked values, SMB logins and Samba passwords, encrypted | off this machine, next to your other backups |
| `~/.config/server-rebuild/archive-passphrase` | the archive passphrase (mode 600) | **in your password manager** |
| vault passphrase | (not stored anywhere) | **in your password manager** |

All of these are git-ignored, so they can't be committed to this repo. Without the passphrases, the vault and the
archive can't be opened.

## Troubleshooting

| Problem | Fix |
|---|---|
| `gpg isn't installed` | `sudo apt install gnupg` |
| SSH test fails | Check the address and that OpenSSH is running on the server (`sudo apt install openssh-server`) |
| Forgot the vault passphrase | Delete `secrets.gpg` and run `setup.py secrets` again to re-enter everything |
| `status` lists values you skipped | Run `setup.py secrets <server>`; it asks only for those |
