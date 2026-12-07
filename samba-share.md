# Samba share: manual

[← helpful-scripts](README.md)

Makes a Linux user's home folder available as a network drive on a Windows PC.

- [What you need](#what-you-need)
- [Set it up](#set-it-up)
- [Connect from Windows](#connect-from-windows)
- [Changes and extras](#changes-and-extras)
- [Troubleshooting](#troubleshooting)
- [Remove it](#remove-it)

## What you need

- An Ubuntu server and a user who can use sudo.
- The server's IP address: run `hostname -I` on it.
- Two names you choose:
  - `devicename`: the share name you'll see in Windows, for example the server's name
  - `username`: your Ubuntu user

## Set it up

1. Install Samba:
   ```
   sudo apt install samba -y
   ```
2. Open the config:
   ```
   sudo nano /etc/samba/smb.conf
   ```
3. Under `[global]`, make sure it says:
   ```
   workgroup = WORKGROUP
   ```
4. At the very end of the file, paste:
   ```
   [devicename]
       path = /home/username
       valid users = @username
       browsable = yes
       writeable = yes
       read only = no
   ```
5. Save and exit: **Ctrl+S**, then **Ctrl+X**.
6. Check the config for mistakes:
   ```
   testparm -s
   ```
7. Give your user a Samba password. It can differ from the login password:
   ```
   sudo smbpasswd -a username
   ```
   Type the password twice.
8. Apply the change:
   ```
   sudo systemctl restart smbd
   ```
9. If the firewall is on (`sudo ufw status` says `active`), allow Samba:
   ```
   sudo ufw allow samba
   ```

## Connect from Windows

1. Open File Explorer, then **This PC**, then **Map network drive**.
2. Pick a drive letter. For the folder, enter `\\server-ip\devicename`.
3. Tick **Reconnect at sign-in**, and also **Connect using different credentials**.
4. Sign in with `username` and the Samba password. Tick **Remember my credentials**.

## Changes and extras

- **Change the Samba password:** `sudo smbpasswd username`
- **Share another folder:** add another `[name]` section with its own `path`, then restart `smbd`.
- **Read-only share:** set `writeable = no` and `read only = yes`.
- **Back it up:** [server-rebuild](server-rebuild/README.md) keeps `smb.conf` in its snapshots, and the Samba password
  in its vault.

## Troubleshooting

| Problem | Fix |
|---|---|
| Windows: "The network path was not found" | Wrong IP or share name. On the server, `testparm -s` lists the share names, and `hostname -I` shows the IP |
| Windows: "Access is denied" or keeps asking for the password | Run `sudo smbpasswd -a username` again. In Windows, remove the old login under Credential Manager → Windows Credentials |
| Can open it but not write | Check `writeable = yes`, and that the user owns the folder: `ls -ld /home/username` |
| `testparm` reports an error | It gives the line number: fix that line in `smb.conf` |
| Works, then stops after a while | Give the server a fixed IP: a DHCP reservation in your router |

## Remove it

Delete the `[devicename]` section from `/etc/samba/smb.conf`, then run `sudo systemctl restart smbd`.

To remove Samba completely:
```
sudo apt purge samba -y && sudo apt autoremove -y
```
