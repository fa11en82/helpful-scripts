# up: update everything with one command

[← helpful-scripts](README.md)

`up` updates the package lists, shows what will be upgraded, waits for **Enter**, then upgrades and cleans up
(dist-upgrade, autoremove, autoclean).

## Install

```
sudo curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/up.sh -o /usr/bin/up
sudo chmod a+x /usr/bin/up
```

## Use

```
up
```
Reboot afterwards if a new kernel was installed:
```
sudo reboot
```
The [login screen](login-screen.md) shows **"\*\* Reboot Required \*\*"** when a newer kernel is installed than the one running.

On a new server, run `up` first: everything else then installs current versions.
