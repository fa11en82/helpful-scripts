# Share a home folder with Windows (Samba)

[← helpful-scripts](README.md)

Makes a Linux user's home folder available as a network drive on a Windows PC.
Replace `devicename` with the share name you want to see in Windows and `username` with your Ubuntu user.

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
6. Give your user a Samba password (it can differ from the login password):
   ```
   sudo smbpasswd -a username
   ```
   and type the password twice.
7. Apply the change:
   ```
   sudo systemctl restart smbd
   ```
8. On the Windows PC: File Explorer → **This PC** → **Map network drive**, folder `\\server-ip\devicename`,
   and sign in with the username and Samba password.
