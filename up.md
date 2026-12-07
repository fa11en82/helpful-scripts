# up: manual

[← helpful-scripts](README.md)

`up` updates everything with one command:
1. It refreshes the package lists.
2. It shows what will be upgraded and waits for **Enter**.
3. It upgrades everything (`dist-upgrade`, which also installs new kernels).
4. It removes packages nothing needs any more and cleans the download cache.

- [What you need](#what-you-need)
- [Install](#install)
- [Use](#use)
- [What it runs](#what-it-runs)
- [Troubleshooting](#troubleshooting)
- [Remove it](#remove-it)

## What you need

Ubuntu or Debian, and a user who can use sudo.

## Install

Download it straight to `/usr/bin/up`:
```
sudo curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/up.sh -o /usr/bin/up
sudo chmod a+x /usr/bin/up
```
Or by hand: `sudo nano /usr/bin/up`, paste the contents of [up.sh](up.sh), press **Ctrl+S** then **Ctrl+X**, and
run `sudo chmod a+x /usr/bin/up`.

To update `up` itself, run the same download again.

## Use

```
up
```
Type your sudo password if asked, check the list of upgrades, and press **Enter** to go ahead or **Ctrl+C** to stop.

Reboot afterwards if a new kernel was installed:
```
sudo reboot
```
The [login screen](login-screen.md) shows **"\*\* Reboot Required \*\*"** when a newer kernel is installed than the
one running.

On a new server, run `up` first, so that everything installed afterwards is a current version.

## What it runs

```
sudo apt-get update -y
sudo apt list --upgradable
read -p "Press enter to continue"
sudo apt-get dist-upgrade -y
sudo apt-get autoremove -y
sudo apt-get autoclean -y
```

## Troubleshooting

| Message | Fix |
|---|---|
| `up: command not found` | Not installed, or not executable: repeat [Install](#install) |
| `Could not get lock /var/lib/dpkg/lock-frontend` | Automatic updates are running. Wait a few minutes and try again |
| `The following packages have been kept back` | Usually a phased update that arrives on its own within days. Leave it |
| A service restart prompt appears | `needrestart` is asking. The [login screen](login-screen.md) setup with `--all` makes it restart services automatically |

## Remove it

```
sudo rm /usr/bin/up
```
