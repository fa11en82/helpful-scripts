# Commands

[← helpful-scripts](README.md)

Every command for the tools in this repo on one page. The manual linked in each heading has the details.
In `server-rebuild`, run the commands from the `server-rebuild` folder.

- [up](#up)
- [Login screen](#login-screen)
- [Samba share](#samba-share)
- [server-rebuild](#server-rebuild): [setup.py](#setuppy), [snapshot.py](#snapshotpy), [recover.py](#recoverpy),
  [healthcheck.py](#healthcheckpy), [secrets_archive.py](#secrets_archivepy), [schedule](#schedule)

## up

[Manual](up.md)
```
sudo curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/up.sh -o /usr/bin/up && sudo chmod a+x /usr/bin/up   # install
up                                   # update, show upgrades, Enter, upgrade, clean up
sudo reboot                          # if a new kernel was installed
sudo rm /usr/bin/up                  # remove
```

## Login screen

[Manual](login-screen.md)
```
curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash               # login screen only
curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash -s -- --all   # + everyday tools, needrestart auto-restart
run-parts --lsbsysinit /etc/update-motd.d    # preview it without logging out
```

## Samba share

[Manual](samba-share.md)
```
sudo apt install samba -y            # install
sudo nano /etc/samba/smb.conf        # add the [devicename] share
testparm -s                          # check the config, list the shares
sudo smbpasswd -a username           # set a user's Samba password (again to change it)
sudo systemctl restart smbd          # apply changes
sudo ufw allow samba                 # if the firewall is on
hostname -I                          # the server's IP for \\server-ip\devicename
```

## server-rebuild

```
git clone https://github.com/fa11en82/helpful-scripts.git && cd helpful-scripts/server-rebuild
```

### setup.py

[Manual](server-rebuild/docs/setup.md)
```
python3 setup.py                     # everything still missing: config, first snapshots, secrets, archive
python3 setup.py config              # your servers → devices.conf
python3 setup.py secrets             # blanked values, SMB logins, Samba passwords → secrets.gpg
python3 setup.py secrets web1        # only for these servers
python3 setup.py secrets --all       # ask again for values already stored
python3 setup.py archive             # secrets archive: passphrase, primary + alternates, files
python3 setup.py status              # what's still missing (names only)
```

### snapshot.py

[Manual](server-rebuild/docs/snapshot.md)
```
python3 snapshot.py                  # every server
python3 snapshot.py web1 db1         # only these
python3 snapshot.py --config x.conf  # another config file
```

### recover.py

[Manual](server-rebuild/docs/recover.md)
```
ssh-copy-id user@new-address                      # first: key login to the fresh server
python3 recover.py --remote server2 --dry-run     # what it would do
python3 recover.py --remote server2               # rebuild it from here
python3 recover.py --remote server1 server2       # several, in their `order`
python3 recover.py --snapshots ~/snapshots        # on the server itself
python3 recover.py --list                         # steps, and which are done
python3 recover.py --from 6                       # continue from a step
python3 recover.py --only 12                      # one step again (12 = health check)
python3 recover.py --device web1                  # if the hostname isn't set yet
python3 recover.py --secrets /path/secrets.gpg    # vault somewhere else
```

### healthcheck.py

[Manual](server-rebuild/docs/healthcheck.md)
```
python3 healthcheck.py                         # this server
python3 healthcheck.py --all                   # every server in devices.conf
python3 healthcheck.py --all --quiet           # only problems and suggestions
python3 healthcheck.py --all --json            # one JSON line per server
python3 healthcheck.py --speed 1000 --ping 192.0.2.10   # without a devices.conf
```

### secrets_archive.py

[Manual](server-rebuild/docs/secrets-archive.md)
```
python3 secrets_archive.py setup               # passphrase, primary + alternate locations, files per server
python3 secrets_archive.py run                 # make the archive, check it, copy it everywhere
python3 secrets_archive.py list                # newest archive (primary first, then alternates) and its files
python3 secrets_archive.py restore web1 --dry-run   # what would change
python3 secrets_archive.py restore web1        # asks, then writes
sudo python3 secrets_archive.py stage --install /etc/samba/credentials/*   # on a server: root-only files
sudo python3 secrets_archive.py stage --uninstall
```

### Schedule

`crontab -e` on the machine that holds the snapshots:
```
30 23 * * * cd ~/helpful-scripts/server-rebuild && python3 snapshot.py >> snapshot.log 2>&1
55 23 * * * cd ~/helpful-scripts/server-rebuild && python3 secrets_archive.py run >> secrets-archive.log 2>&1
40 2 * * 5  cd ~/helpful-scripts/server-rebuild && python3 healthcheck.py --all --quiet > health.txt || mail -s "health" you@example.com < health.txt
```
