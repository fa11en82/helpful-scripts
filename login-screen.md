# Login screen: manual

Shows system info with the Ubuntu logo, the kernel check and Ubuntu's system summary every time you log in
(SSH or console). Tested on **Ubuntu 26.04 LTS**; works the same on 24.04 (see step 3).

[← helpful-scripts](README.md)

- [What you need](#what-you-need)
- [Quick way](#quick-way) (the script, with its options)
- [Steps](#steps) (the same by hand)
- [Coming from the old neofetch version?](#coming-from-the-old-neofetch-version)
- [Result](#result)
- [Troubleshooting](#troubleshooting)
- [Remove it](#remove-it)

## What you need

Ubuntu 24.04 or newer, a user who can use sudo, and internet access (fastfetch is downloaded).

## Quick way

[`setup-login-screen.sh`](setup-login-screen.sh) does all the steps below in one go:
```
curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash -s -- --all
```
`--all` also installs the everyday tools (git, vim, htop, unrar-free, curl) and makes `needrestart` restart services
automatically after updates, which is what a new server wants. Leave off `-s -- --all` to set up only the login screen.
Log out and back in to see it.

| Option | What it does |
|---|---|
| *(none)* | fastfetch, the two login scripts, Ubuntu's help text and news banner turned off, neofetch removed |
| `--all` | also: git, vim, htop, unrar-free and curl, and needrestart set to restart services automatically |

Or download it first and look before you run it:
```
curl -fsSLO https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh
less setup-login-screen.sh
sudo bash setup-login-screen.sh --all
```

It's safe to run again: it only changes what differs. It also fixes servers with the old **neofetch** login screen
(every login says `/usr/bin/neofetch: not found` once neofetch is gone): it removes neofetch, installs fastfetch,
replaces the two login scripts (the old ones are backed up in `/var/backups/login-screen-<date>/`) and checks the
login screen builds without errors.

The rest of this page is the same thing by hand.

It uses the scripts in the [`motd`](motd) folder of this repo. Ubuntu builds the login message by running
every executable script in `/etc/update-motd.d/` in name order, so `00-fastfetch` comes first.

## Steps

1. Switch to the root user:
   ```
   sudo su -
   ```
2. Let `needrestart` restart services automatically after updates instead of asking each time:
   ```
   sed -i "s/#\$nrconf{restart} = 'i';/\$nrconf{restart} = 'a';/" /etc/needrestart/needrestart.conf
   ```
   (Optional) also hide its "newer kernel available" pop-up, since the login screen already shows that:
   ```
   sed -i 's/#$nrconf{kernelhints} = -1;/$nrconf{kernelhints} = -1;/' /etc/needrestart/needrestart.conf
   ```
3. Install fastfetch and a few everyday tools:
   ```
   apt install fastfetch git vim htop unrar-free curl -y
   ```
   On **Ubuntu 24.04** fastfetch isn't in the standard repositories yet. Add its PPA first:
   ```
   add-apt-repository ppa:zhangsongcui3371/fastfetch -y && apt update
   ```
4. Turn off Ubuntu's help text and news banner:
   ```
   chmod -x /etc/update-motd.d/10-help-text /etc/update-motd.d/50-motd-news
   ```
5. Add the two login scripts. Either download them:
   ```
   curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/motd/00-fastfetch -o /etc/update-motd.d/00-fastfetch
   curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/motd/01-custom   -o /etc/update-motd.d/01-custom
   ```
   or create each one with `nano /etc/update-motd.d/<name>`, paste the contents of
   [`motd/00-fastfetch`](motd/00-fastfetch) and [`motd/01-custom`](motd/01-custom), then **Ctrl+S**, **Ctrl+X**.
6. Make them executable:
   ```
   chmod +x /etc/update-motd.d/00-fastfetch /etc/update-motd.d/01-custom
   ```
7. Preview it without logging out:
   ```
   run-parts --lsbsysinit /etc/update-motd.d
   ```
   then log out and back in (or reboot) to see it for real.

## Coming from the old neofetch version?

neofetch is no longer maintained and was removed from newer Ubuntu releases. If you followed the old steps:

```
sudo apt remove neofetch -y
sudo sed -i '/neofetch/d' /etc/update-motd.d/01-custom
```
then do steps 3, 5 and 6 to add fastfetch. Otherwise every login shows `/usr/bin/neofetch: not found`.

## Result

Looks like this, but in color:

```
                             ....
              .',:clooo:  .:looooo:.
           .;looooooooc  .oooooooooo'
        .;looooool:,''.  :ooooooooooc
       ;looool;.         'oooooooooo,
      ;clool'             .cooooooc.  ,,
         ...                ......  .:oo,
  .;clol:,.                        .loooo'
 :ooooooooo,                        'ooool
'ooooooooooo.                        loooo.
'ooooooooool                         coooo.
 ,loooooooc.                        .loooo.
   .,;;;'.                          ;ooooc
       ...                         ,ooool.
    .cooooc.              ..',,'.  .cooo.
      ;ooooo:.           ;oooooooc.  :l.
       .coooooc,..      coooooooooo.
         .:ooooooolc:. .ooooooooooo'
           .':loooooo;  ,oooooooooc
               ..';::c'  .;loooo:'   username@servername
                                     -------------------
                                     OS: Ubuntu 26.04.1 LTS (Resolute Raccoon) x86_64
                                     Host: server model
                                     Kernel: Linux 7.0.0-44-generic
                                     Uptime: 1 hour, 48 mins
                                     Packages: 834 (dpkg), 3 (snap)
                                     Shell: sh
                                     CPU: CPU type
                                     GPU: GPU type
                                     Memory: 968.04 MiB / 7.13 GiB (13%)
                                     Swap: 0 B / 4.00 GiB (0%)
                                     Disk (/): 13.98 GiB / 454.37 GiB (3%) - ext4
                                     Local IP (eno1): your ipv4
                                     Locale: en_US.UTF-8

Welcome to Ubuntu 26.04.1 LTS (GNU/Linux 7.0.0-44-generic x86_64)
Highest Kernel: 7.0.0-44-generic
Running Kernel: 7.0.0-44-generic

 System information as of Fri Dec  4 04:09:57 AM 2026

  System load:           0.2
  Usage of /:            3.1% of 454.37GB
  Memory usage:          10%
  Swap usage:            0%
  Temperature:           38.0 C
  Processes:             192
  Users logged in:       0
  IPv4 address for eno1: your ipv4
  IPv6 address for eno1: your ipv6
```

## Troubleshooting

| Problem | Fix |
|---|---|
| Every login says `/usr/bin/neofetch: not found` | Run the [quick way](#quick-way) again, or see [Coming from the old neofetch version?](#coming-from-the-old-neofetch-version) |
| `Unable to locate package fastfetch` | Ubuntu 24.04: add the PPA (step 3). The script does this itself |
| No logo or colors over SSH | Check `00-fastfetch` has `--pipe false`. Your terminal must support color |
| Login screen doesn't change | It's built at login: log out and back in. Preview it with `run-parts --lsbsysinit /etc/update-motd.d` |
| "Reboot Required" stays after a reboot | The newest kernel isn't the one booting. Check `uname -r` against `ls /boot/vmlinuz-*`, then run `sudo update-grub` and reboot |

## Remove it

```
sudo rm /etc/update-motd.d/00-fastfetch /etc/update-motd.d/01-custom
sudo chmod +x /etc/update-motd.d/10-help-text /etc/update-motd.d/50-motd-news   # Ubuntu's own text back
sudo apt remove fastfetch -y                                                     # optional
```
Files that the script replaced are kept in `/var/backups/login-screen-<date>/`.
