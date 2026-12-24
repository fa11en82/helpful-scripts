#!/bin/bash
# up: update everything in one command (shows what will be upgraded, waits for Enter, then upgrades and cleans up).
#
# Install:
#   sudo nano /usr/bin/up        (paste this whole file, then Ctrl+S, Ctrl+X)
#   sudo chmod a+x /usr/bin/up
# or download it directly:
#   sudo curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/up.sh -o /usr/bin/up && sudo chmod a+x /usr/bin/up
#
# Use:  up
case "$1" in
  -h|--help)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 0 ;;
  "") ;;
  *) echo "up: unknown option '$1' (up --help)" >&2; exit 2 ;;
esac
sudo apt-get update -y
sudo apt list --upgradable
read -p "Press enter to continue"
sudo apt-get dist-upgrade -y
sudo apt-get autoremove -y
sudo apt-get autoclean -y
