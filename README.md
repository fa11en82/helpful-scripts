# helpful-scripts

Scripts and notes for setting up and looking after Ubuntu servers (tested on Ubuntu 26.04 LTS, works on 24.04).

| Tool | What it does | Instructions |
|---|---|---|
| [up.sh](up.sh) | `up`: update, upgrade and clean up all packages with one command | [up](up.md) |
| [setup-login-screen.sh](setup-login-screen.sh) | A fastfetch login screen with system info and a reboot-needed warning (also fixes the old neofetch one) | [login screen](login-screen.md) |
| [samba-share.md](samba-share.md) | Share your home folder with a Windows PC | [Samba share](samba-share.md) |
| [server-rebuild/](server-rebuild) | Snapshot your servers' setup, rebuild any of them step by step, keep secrets in an encrypted vault, and health-check them with suggestions | [server-rebuild](server-rebuild/README.md) |

## New server: in this order

1. [up](up.md): update everything first.
2. [Login screen](login-screen.md).
3. (Optional) [Samba share](samba-share.md).
4. (Recommended) Add it to [server-rebuild](server-rebuild/README.md) so you can rebuild it if it ever dies.
