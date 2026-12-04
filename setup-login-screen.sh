#!/bin/bash
# setup-login-screen.sh: set up (or repair) the fastfetch login screen from login-screen.md in one go.
# Safe to run again: it only changes what differs, and backs up anything it replaces.
#
#   sudo bash setup-login-screen.sh          login screen only
#   sudo bash setup-login-screen.sh --all    also: everyday tools + needrestart auto-restart (steps 2 and 3)
#
# or straight from GitHub:
#   curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash
#   curl -fsSL https://raw.githubusercontent.com/fa11en82/helpful-scripts/main/setup-login-screen.sh | sudo bash -s -- --all
set -eu
ALL=no; [ "${1:-}" = "--all" ] && ALL=yes
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
D=/etc/update-motd.d
BAK=/var/backups/login-screen-$(date +%F-%H%M%S)
backup() { [ -e "$1" ] || return 0; mkdir -p "$BAK"; cp -a "$1" "$BAK/"; echo "  backed up $1 -> $BAK/"; }
. /etc/os-release
echo "== $(hostname): $PRETTY_NAME"

echo "== fastfetch"
if command -v fastfetch >/dev/null; then echo "  already installed ($(fastfetch --version | head -1))"
else
  apt-get update -qq
  if ! apt-cache show fastfetch >/dev/null 2>&1; then        # e.g. Ubuntu 24.04: not in the standard repositories
    echo "  adding the fastfetch PPA"
    apt-get install -y -qq software-properties-common >/dev/null
    add-apt-repository -y ppa:zhangsongcui3371/fastfetch >/dev/null; apt-get update -qq
  fi
  apt-get install -y -qq fastfetch >/dev/null && echo "  installed $(fastfetch --version | head -1)"
fi

if [ $ALL = yes ]; then
  echo "== everyday tools"
  apt-get install -y -qq git vim htop unrar-free curl >/dev/null && echo "  git vim htop unrar-free curl installed"
  echo "== needrestart: restart services automatically"
  NR=/etc/needrestart/needrestart.conf
  if [ -f $NR ]; then
    if grep -q "^\$nrconf{restart} = 'a';" $NR; then echo "  already set"
    else backup $NR; sed -i "s/^#\?\$nrconf{restart} = '[ail]';/\$nrconf{restart} = 'a';/" $NR; echo "  set"; fi
  else echo "  needrestart not installed, skipped"; fi
fi

echo "== neofetch (old version of this setup)"
if dpkg -s neofetch >/dev/null 2>&1; then apt-get remove -y -qq neofetch >/dev/null && echo "  removed"; else echo "  not installed"; fi

echo "== Ubuntu help text and news banner"
for f in 10-help-text 50-motd-news; do
  if [ -x $D/$f ]; then chmod -x $D/$f && echo "  turned off $f"; else echo "  $f already off"; fi
done

echo "== login scripts"
write() {  # write $1 with stdin content, only if different
  local new; new=$(cat)
  if [ -f "$D/$1" ] && [ "$(cat "$D/$1")" = "$new" ]; then echo "  $1 already up to date"
  else backup "$D/$1"; printf '%s\n' "$new" > "$D/$1"; echo "  wrote $1"; fi
  chmod 755 "$D/$1"
}
write 00-fastfetch <<'S'
#!/bin/sh
# System info with the distro logo, shown first at every login.
# --pipe false keeps the colors when the login message is generated.
fastfetch --pipe false
S
write 01-custom <<'S'
#!/bin/sh
# Shows the running kernel and the newest installed one, and warns when a reboot is needed.
HIGHEST_KERNEL=$(find /boot/vmlinuz-* | sort -V | tail -n 1 | sed 's|.*vmlinuz-||')
RUNNING_KERNEL=$(uname -r)
echo "Highest Kernel: $HIGHEST_KERNEL
Running Kernel: $RUNNING_KERNEL"
if [ "$HIGHEST_KERNEL" != "$RUNNING_KERNEL" ]; then
  echo "** Reboot Required **"
fi
S

echo "== check"
out=$(run-parts --lsbsysinit $D 2>&1 | sed 's/\x1b\[[0-9;?]*[A-Za-z]//g')
if grep -q "not found" <<<"$out"; then echo "  !! a login script reports an error:"; grep "not found" <<<"$out" | sed 's/^/     /'
else echo "  login screen builds without errors"; fi
grep -q "OS:" <<<"$out" && echo "  fastfetch output: ok" || echo "  !! fastfetch output missing"
echo "== done. Log out and back in to see it, or preview now with:  run-parts --lsbsysinit $D"
