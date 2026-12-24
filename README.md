# helpful-scripts

Scripts and notes for setting up and looking after Ubuntu servers (tested on Ubuntu 26.04 LTS, works on 24.04).

| Tool | What it does | Manual |
|---|---|---|
| [up.sh](up.sh) | `up`: update, upgrade and clean up all packages with one command | [up manual](up.md) |
| [setup-login-screen.sh](setup-login-screen.sh) | A fastfetch login screen with system info and a reboot-needed warning (also fixes the old neofetch one) | [login screen manual](login-screen.md) |
| [samba-share.md](samba-share.md) | Share your home folder with a Windows PC | [Samba share manual](samba-share.md) |
| [server-rebuild/](server-rebuild) | Snapshot your servers' setup, rebuild any of them step by step, keep secrets in an encrypted vault and archive (primary + alternates), and health-check them with suggestions | [server-rebuild](server-rebuild/README.md) (one manual per tool) |

## New server: in this order

1. [up](up.md): update everything first.
2. [Login screen](login-screen.md).
3. (Optional) [Samba share](samba-share.md).
4. (Recommended) Add it to [server-rebuild](server-rebuild/README.md) so you can rebuild it if it ever dies.

Each manual covers what you need, setup, every option, what it changes, troubleshooting and how to remove it.

**All commands on one page:** [COMMANDS.md](COMMANDS.md).

## Questions and feedback

Found a bug or have an idea? [Open an issue](https://github.com/fa11en82/helpful-scripts/issues). For questions, or just to say hi, come to [#repo-chat](https://discord.gg/bEDxMuupYX) on my Discord server,
or message me there: [fa11en82](https://discord.com/users/495083764758872064).

## License

MIT. See [LICENSE](LICENSE).
