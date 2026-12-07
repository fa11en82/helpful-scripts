# helpful-scripts

Things that help when setting up an Ubuntu server (tested on Ubuntu 26.04 LTS, works on 24.04).

| File | What it's for |
|---|---|
| [up.sh](up.sh) | `up`: one command to update, upgrade and clean up all packages |
| [setup-login-screen.sh](setup-login-screen.sh) | Sets up (or repairs) the fastfetch login screen in one go |
| [login-screen.md](login-screen.md) | The same login screen, step by step by hand, with a picture of the result |
| [motd/](motd) | The two login scripts the login screen uses (`00-fastfetch`, `01-custom`) |
| [samba-share.md](samba-share.md) | Share a home folder with a Windows PC over Samba |
| [server-rebuild/](server-rebuild) | Snapshot the setup of one or more servers (secrets blanked) and rebuild any of them step by step, with a health check that suggests improvements |

## Setting up a new server: do these in order

### 1. Install `up` and update everything first

Updating first means the rest installs current versions, and the kernel check on the login screen
starts from a clean state.

```
sudo curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/up.sh -o /usr/bin/up
sudo chmod a+x /usr/bin/up
up
```
`up` lists what will be upgraded and waits for **Enter** before upgrading. Reboot afterwards if a new kernel was installed:
```
sudo reboot
```

### 2. Set up the login screen

**Quick way:** run the setup script. `--all` also installs the everyday tools (git, vim, htop, unrar-free, curl)
and makes `needrestart` restart services automatically after updates, which is what a new server wants:
```
curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash -s -- --all
```
Leave off `-s -- --all` to set up only the login screen.

**By hand:** follow [login-screen.md](login-screen.md) instead. Same result.

Then log out and back in to see it.

### 3. (Optional) Share your home folder with Windows

Follow [samba-share.md](samba-share.md). It doesn't depend on steps 1 and 2, so you can do it any time.

### 4. (Recommended) Keep a rebuild snapshot

Once a server is set up the way you like, add it to [server-rebuild](server-rebuild): a nightly snapshot of its
setup (fstab, settings, services, Docker compose, cron, your scripts; secrets blanked) that `recover.py` can rebuild
it from on new hardware, step by step, plus `healthcheck.py` to check it runs as well as it should.

## Already set up an older version?

If a server has the old **neofetch** login screen (every login shows `/usr/bin/neofetch: not found`
once neofetch is gone), run the setup script on it:
```
curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash
```
It removes neofetch, installs fastfetch, replaces the two login scripts (backing up the old ones in
`/var/backups/login-screen-<date>/`) and checks the login screen builds without errors.
It's safe to run again: it only changes what differs.

## Keeping it up to date

Run `up` whenever you want to update. The login screen shows **"\*\* Reboot Required \*\*"** when a newer
kernel has been installed than the one running.
