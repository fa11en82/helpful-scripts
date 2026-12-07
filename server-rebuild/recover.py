#!/usr/bin/env python3
"""recover.py – rebuild a server from its snapshot (made by snapshot.py), step by step.

On the new server (fresh Ubuntu, same hostname and user as before), with this folder and the snapshots on it:
    python3 recover.py                       # all steps for this machine (device = hostname)
    python3 recover.py --dry-run             # show what it would do, change nothing
    python3 recover.py --list                # the steps, and which are done
    python3 recover.py --only 4              # run one step again
    python3 recover.py --from 6              # continue from a step
    python3 recover.py --device web1         # if the hostname isn't set yet

From the machine that holds the snapshots, for one or more servers (in their rebuild order):
    python3 recover.py --remote web1 db1     # copies this kit + each one's snapshot over, then runs it there

Blanked secrets (REDACTED in the snapshot) are asked for when a file that needs them is put back: type the value, or
press Enter to skip and fill it in later (it's listed at the end). Nothing you type is stored by this script.
Every step checks what's already in place, so it's safe to run again. Files it replaces are kept as *.before-recover.
"""
import argparse, getpass, glob, json, os, re, shutil, socket, subprocess, sys, time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
HOME = os.path.expanduser("~")
G, Y, RD, B, N = ("\033[32m", "\033[33m", "\033[31m", "\033[1m", "\033[0m") if sys.stdout.isatty() else ("",) * 5
LATER, DRY = [], False
CONF_PATH = None
VAULT = {"values": {}, "logins": {}, "samba": {}}    # from secrets.gpg (setup.py secrets), only this device's part
DEV, SNAP, CONF = "", "", {}

class Fail(Exception): pass

# ------------------------------------------------------------------ helpers
def say(m=""): print(m, flush=True)
def ok(m): say(f"  {G}✓{N} {m}" if not DRY else f"  · (dry run) {m}")
def note(m): say(f"  · {m}")
def warn(m): say(f"  {Y}!{N} {m}"); LATER.append(m)

def run(cmd, sudo=False, check=True, capture=False, input=None, change=True, quiet=False, env=None):
    cmd = (["sudo"] if sudo else []) + cmd
    if DRY and change:
        if not quiet: note("would run: " + " ".join(cmd)[:160])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    r = subprocess.run(cmd, text=True, input=input, capture_output=capture or quiet, env=env)
    if check and r.returncode != 0: raise Fail(f"failed: {' '.join(cmd)[:160]}" + (f"\n    {(r.stderr or '').strip()[-300:]}" if r.stderr else ""))
    return r

def out(cmd, sudo=False):
    """Command output. In a dry run sudo is never used (read what's readable without it)."""
    return subprocess.run((["sudo"] if sudo and not DRY else []) + cmd, capture_output=True, text=True).stdout

def yesno(q, default=True):
    if DRY: note(f"would ask: {q}"); return False
    a = input(f"  ? {q} [{'Y/n' if default else 'y/N'}] ").strip().lower()
    return default if not a else a.startswith("y")

def snap(*p): return os.path.join(SNAP, *p)
def files_in(base):
    """Every file under base, hidden ones included (glob would skip .config, .ssh, .env)."""
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(base) for f in fs)
def lines(*p):
    f = snap(*p)
    return open(f, errors="replace").read().splitlines() if os.path.exists(f) else []

def fill(text, where, current=None, src=None):
    """Put the real value in for every REDACTED in text: from the secrets vault (setup.py secrets) if it's there,
    otherwise ask (with the line it's on; Enter keeps it blank and lists it for later).
    If current (what's in place now) is the same file with the secrets already filled in, it's kept: no questions."""
    if "REDACTED" not in text: return text
    if current and re.fullmatch(re.escape(text).replace("REDACTED", ".+?"), current, re.S): return current
    import vault
    rel = os.path.relpath(src, SNAP) if src else None
    vals = VAULT["values"].get(DEV, {})
    outl, left, used = [], 0, 0
    for l in text.splitlines(keepends=True):
        if rel and "REDACTED" in l:
            orig = l.rstrip("\n"); parts = orig.split("REDACTED"); new = parts[0]
            for n in range(len(parts) - 1):
                v = vals.get(vault.entry_id(rel, orig, n))
                new += (v if v is not None else "REDACTED") + parts[n + 1]; used += v is not None
            l = new + ("\n" if l.endswith("\n") else "")
        while "REDACTED" in l:
            if DRY: note(f"would ask for a blanked value in {where}: {l.strip()[:90]}"); left += 1; break
            show = l.strip().replace("REDACTED", "▒▒▒")[:110]
            v = getpass.getpass(f"  ? {where}: value for ▒▒▒ in  {show}\n    (hidden, Enter = skip): ")
            if not v: left += 1; break
            l = l.replace("REDACTED", v, 1)
        outl.append(l)
    if used: note(f"{where}: {used} value(s) from the secrets vault")
    if left: warn(f"{where}: {left} blanked value(s) still REDACTED: fill them in by hand, or store them with setup.py secrets")
    return "".join(outl)

def put_root(dest, data, mode="644"):
    """Write data to a root-owned file; keep a different existing file as .before-recover. Returns True if changed."""
    cur = out(["cat", dest], sudo=True) if os.path.exists(dest) else None
    if cur == data: return False
    if DRY: note(f"would write {dest}"); return True
    if cur is not None: run(["cp", "-a", dest, dest + ".before-recover"], sudo=True, quiet=True)
    run(["install", "-D", "-m", mode, "/dev/stdin", dest], sudo=True, input=data, quiet=True)
    return True

def put_user(dest, data, mode=None):
    if os.path.exists(dest) and open(dest, errors="replace").read() == data: return False
    if DRY: note(f"would write {dest}"); return True
    if os.path.exists(dest): shutil.copy2(dest, dest + ".before-recover")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    open(dest, "w").write(data)
    if mode: os.chmod(dest, mode)
    return True

def cur_root(path): return out(["cat", path], sudo=True) if os.path.exists(path) else None
def cur_user(path): return open(path, errors="replace").read() if os.path.isfile(path) else None

def installed(pkg): return out(["dpkg-query", "-W", "-f=${Status}", pkg]).endswith("install ok installed")
def have(cmd): return shutil.which(cmd) is not None

# ------------------------------------------------------------------ steps
def s_check():
    info = dict(l.split(" ", 1) for l in lines("system", "info", "system.txt") if " " in l)
    note(f"device {DEV}, snapshot {SNAP}")
    if info: note(f"snapshot was taken from: {info.get('os', '?')}, kernel {info.get('kernel', '?')}, user {info.get('user', '?')}")
    host, user = socket.gethostname(), getpass.getuser()
    if os.geteuid() == 0: raise Fail("run this as your normal user, not root (it uses sudo where needed)")
    if host != DEV: warn(f"this machine is '{host}', the snapshot is '{DEV}': set it with `sudo hostnamectl set-hostname {DEV}` and log in again")
    if info.get("user") and info["user"] != user:
        warn(f"the snapshot's user was '{info['user']}', you are '{user}': files go to your home ({HOME}); paths inside configs may still say /home/{info['user']}")
    old = [l.split()[2].split("/")[0] for l in lines("system", "info", "network.txt")
           if len(l.split()) > 2 and l.split()[1] == "UP" and re.match(r"\d+\.", l.split()[2]) and not l.startswith(("lo", "docker", "br-", "veth"))]
    now = out(["hostname", "-I"]).split()
    if old and not set(old) & set(now): warn(f"this machine has {' '.join(now) or 'no address'}, before it had {' '.join(old)}: update your router's DHCP reservation (new network card = new MAC)")
    elif old: ok(f"address {' '.join(set(old) & set(now))} as before")
    if not DRY: run(["sudo", "-v"], change=False); ok("sudo works")

def s_packages():
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    run(["apt-get", "update", "-q"], sudo=True, env=env, quiet=True)
    run(["apt-get", "-y", "-q", "dist-upgrade"], sudo=True, env=env, quiet=True); ok("system updated")
    skip = re.compile(r"^(linux-|ubuntu-|grub|shim|snapd$|cloud-init|docker|containerd|lib|gir1|fonts-|language-pack)")
    want = [p.strip() for p in lines("system", "info", "packages-manual.txt") if p.strip() and not skip.match(p.strip())]
    miss = [p for p in want if not installed(p)]
    avail = [p for p in miss if "Candidate: (none)" not in (o := out(["apt-cache", "policy", p])) and "Candidate:" in o]
    if avail: run(["apt-get", "install", "-y", "-q", *avail], sudo=True, env=env, check=False, quiet=True); ok(f"installed {len(avail)} package(s): {' '.join(avail)[:200]}")
    else: ok("packages: all the old server's packages are here")
    gone = sorted(set(miss) - set(avail))
    if gone: note(f"not in this Ubuntu's apt sources (yet): {' '.join(gone)[:200]} (step 5 adds your extra apt sources, then installs them)")
    for l in lines("system", "info", "snaps.txt"):
        name = l.split()[0] if l.split() else ""
        if name and not re.match(r"^(core\d*|snapd|bare|gnome-|gtk-|lxd)", name) and name not in out(["snap", "list"]):
            run(["snap", "install", name], sudo=True, check=False, quiet=True); ok(f"snap {name}")
    uses_docker = "server" in "".join(lines("system", "info", "docker.txt")[:1]) or os.path.isdir(snap("compose"))
    if uses_docker and not have("docker"):
        run(["sh", "-c", "curl -fsSL https://get.docker.com | sh"], sudo=True); ok("Docker installed (get.docker.com)")
    if uses_docker and "docker" not in out(["id", "-nG"]).split():
        run(["usermod", "-aG", "docker", getpass.getuser()], sudo=True); warn("you were added to the docker group: log out and in once (sudo is used for Docker until then)")

def s_hosts():
    cur = open("/etc/hosts").read()
    add = [l for l in lines("system", "etc", "hosts") if l.strip() and not l.startswith("#") and not re.match(r"^(127\.|::1|fe00|ff0[02])", l)
           and l.split()[0] not in [x.split()[0] for x in cur.splitlines() if x.split()]]
    if add: put_root("/etc/hosts", cur.rstrip("\n") + "\n" + "\n".join(add) + "\n"); ok(f"/etc/hosts: {len(add)} name(s) added")
    else: ok("/etc/hosts already has every name")

def s_mounts():
    want = [l for l in lines("system", "etc", "fstab") if l.strip() and not l.lstrip().startswith("#")]
    cur = open("/etc/fstab").read()
    have_mp = {l.split()[1] for l in cur.splitlines() if l.split() and not l.lstrip().startswith("#") and len(l.split()) > 1}
    blk = out(["blkid", "-o", "export"], sudo=True)
    add, skipped = [], []
    for l in want:
        f = l.split()
        if len(f) < 4 or f[1] in have_mp or f[1] in ("/", "/boot", "/boot/efi", "none", "swap") or f[2] == "swap": continue
        if f[0].startswith(("UUID=", "LABEL=", "PARTUUID=")):
            k, v = f[0].split("=", 1)
            if f"{k}={v}" not in blk: skipped.append(f"{f[1]} ({f[0]} isn't attached)"); continue
        l = fill(l, f"fstab {f[1]}", None, snap("system", "etc", "fstab"))
        for c in re.findall(r"credentials=([^,\s]+)", l):            # SMB credentials file: never in the snapshot
            if os.path.exists(c) or DRY:
                if DRY and not os.path.exists(c): note(f"would write {c}" + (" (login from the secrets vault)" if c in VAULT["logins"].get(DEV, {}) else " (asks for the login)"))
                continue
            lg = VAULT["logins"].get(DEV, {}).get(c)
            if lg:
                put_root(c, f"username={lg['username']}\npassword={lg['password']}\n" + (f"domain={lg['domain']}\n" if lg.get("domain") else ""), "600")
                ok(f"{c}: SMB login from the secrets vault"); continue
            say(f"  {f[1]} needs its SMB login in {c}:")
            u = input("    username (Enter = skip): ").strip()
            if u:
                p = getpass.getpass("    password (hidden): "); dom = input("    domain (Enter = none): ").strip()
                put_root(c, f"username={u}\npassword={p}\n" + (f"domain={dom}\n" if dom else ""), "600")
            else: warn(f"{f[1]}: create {c} (username=, password=, mode 600) before mounting")
        add.append(l); run(["mkdir", "-p", f[1].replace("\\040", " ")], sudo=True, quiet=True)
    if any(" cifs " in f" {l} " for l in add) and not installed("cifs-utils"): run(["apt-get", "install", "-y", "-q", "cifs-utils"], sudo=True, quiet=True)
    if any(re.search(r"\snfs4?\s", l) for l in add) and not installed("nfs-common"): run(["apt-get", "install", "-y", "-q", "nfs-common"], sudo=True, quiet=True)
    if add:
        put_root("/etc/fstab", cur.rstrip("\n") + "\n# added by recover.py " + time.strftime("%F") + "\n" + "\n".join(add) + "\n")
        run(["systemctl", "daemon-reload"], sudo=True, quiet=True)
        run(["mount", "-a"], sudo=True, check=False)
        ok(f"/etc/fstab: {len(add)} mount(s) added")
    else: ok("/etc/fstab already has every mount")
    for s in skipped: warn(f"not added: {s}: connect the drive and run --only {STEP_NO['s_mounts']}")
    if DRY: return
    mounted = {l.split()[1] for l in open("/proc/mounts")}
    missing = [l.split()[1] for l in want if len(l.split()) > 3 and l.split()[1].startswith("/") and l.split()[2] != "swap"
               and "noauto" not in l.split()[3] and l.split()[1] not in mounted and not any(l.split()[1] in s for s in skipped)]
    for m in missing: warn(f"{m} isn't mounted: `sudo mount {m}`, then `journalctl -b | grep -i mount` for why")
    if not missing: ok("every mount is up")

def s_secret_files():
    """The real secret files (SMB logins, .env, tokens, keys...) from the newest secrets archive (secrets_archive.py):
    primary first, then each alternate. Right after the mounts, since the primary is often on a NAS."""
    import secrets_archive as sa
    a = sa.load_archive_conf(CONF_PATH)
    if not a["locations"]: ok("no secrets archive set up (secrets_archive.py setup): skipped"); return
    if DRY: note(f"would look for the newest secrets archive in: {', '.join(a['locations'])} (in that order) and restore {DEV}'s files"); return
    f, where = sa.find_newest(a)
    if not f: warn("secrets archive: not found in the primary or any alternate: restore its files later with secrets_archive.py restore " + DEV); return
    try:
        pw = getpass.getpass(f"  Passphrase of the secrets archive (Enter = skip this step, hidden): ")
        if not pw: warn("secrets archive skipped: its files aren't restored"); return
        raw = sa.gpg(["--decrypt"], open(f, "rb").read(), pw)
    except ValueError as e: warn(f"secrets archive: couldn't decrypt ({e}): skipped"); return
    finally: sa.cleanup(f)
    import io, tarfile
    t = tarfile.open(fileobj=io.BytesIO(raw))
    ok(f"secrets archive {os.path.basename(f)} from the {where}")
    n = sa.restore_files(t, DEV, apply=True, say=lambda m: say("  " + m.strip() if not m.startswith("  ") else m))
    ok(f"{n} secret file(s) restored" if n else "every secret file is already in place")

ETC_SKIP = re.compile(r"^(fstab|hosts|hostname|samba/|exports|systemd/system/)")
def s_system():
    base = snap("system", "etc"); changed = []
    for f in files_in(base):
        if not os.path.isfile(f): continue
        rel = os.path.relpath(f, base)
        if ETC_SKIP.match(rel): continue
        if rel.startswith("apt/keyrings/"):
            data = open(f, "rb").read(); dest = "/etc/" + rel
            if not os.path.exists(dest) or open(dest, "rb").read() != data:
                if not DRY: run(["install", "-D", "-m", "644", f, dest], sudo=True, quiet=True)
                changed.append(rel)
            continue
        data = fill(open(f, errors="replace").read(), "/etc/" + rel, cur_root("/etc/" + rel), f)
        if rel.startswith("ssh/sshd_config.d/") and not DRY:
            tmp = "/etc/ssh/sshd_config.d/.recover-test.conf"; put_root(tmp, data)
            okk = run(["sshd", "-t"], sudo=True, check=False, quiet=True).returncode == 0
            run(["rm", "-f", tmp], sudo=True, quiet=True)
            if not okk: warn(f"/etc/{rel} fails `sshd -t`: not installed"); continue
        if put_root("/etc/" + rel, data): changed.append(rel)
    for f in sorted(glob.glob(snap("system", "usr", "local", "*", "*"))):
        rel = os.path.relpath(f, snap("system"))
        if put_root("/" + rel, fill(open(f, errors="replace").read(), "/" + rel, cur_root("/" + rel), f), "755"): changed.append("/" + rel)
    ok("system settings: " + (f"{len(changed)} restored: {', '.join(changed)[:300]}" if changed else "already match the snapshot"))
    if any(c.startswith(("apt/sources", "apt/keyrings")) for c in changed):
        env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        run(["apt-get", "update", "-q"], sudo=True, env=env, quiet=True, check=False)
        want = [p.strip() for p in lines("system", "info", "packages-manual.txt") if p.strip()]
        miss = [p for p in want if not installed(p) and "Candidate: (none)" not in (o := out(["apt-cache", "policy", p])) and "Candidate:" in o
                and not re.match(r"^(linux-|grub|shim|docker|containerd)", p)]
        if miss: run(["apt-get", "install", "-y", "-q", *miss], sudo=True, env=env, check=False, quiet=True); ok(f"from your extra apt sources: {' '.join(miss)[:200]}")
    for m in [c for c in changed if c.startswith("modules-load.d/") or c == "modules"]:
        for mod in open(os.path.join(base, m)).read().split():
            if not mod.startswith("#"): run(["modprobe", mod], sudo=True, check=False, quiet=True)
    if any(c.startswith("sysctl") for c in changed): run(["sysctl", "--system"], sudo=True, quiet=True, check=False); ok("kernel settings applied (sysctl --system)")
    if "default/grub" in changed: run(["update-grub"], sudo=True, quiet=True, check=False); warn("GRUB settings restored: reboot once at the end")
    if any(c.startswith("udev/") for c in changed): run(["udevadm", "control", "--reload"], sudo=True, quiet=True, check=False)
    if "systemd/timesyncd.conf" in changed: run(["systemctl", "restart", "systemd-timesyncd"], sudo=True, check=False, quiet=True)
    if any(c.startswith("systemd/resolved") for c in changed): run(["systemctl", "restart", "systemd-resolved"], sudo=True, check=False, quiet=True)
    if any(c.startswith("ssh/") for c in changed): run(["systemctl", "reload", "ssh"], sudo=True, check=False, quiet=True)
    if "docker/daemon.json" in changed and have("docker"): run(["systemctl", "restart", "docker"], sudo=True, check=False, quiet=True)
    rc = snap("system", "info", "root-crontab.txt")
    if os.path.exists(rc):
        now = out(["crontab", "-l", "-u", "root"], sudo=True)
        want = fill(open(rc).read(), "root crontab", now, rc)
        if now.strip() != want.strip():
            run(["crontab", "-u", "root", "-"], sudo=True, input=want); ok("root crontab restored")
        else: ok("root crontab already matches")
    else: note("no root crontab in the snapshot (it's only collected where `sudo -n` works): add root's cron jobs by hand if it had any")

def s_services():
    base = snap("system", "etc", "systemd", "system")
    if not os.path.isdir(base): ok("no custom systemd services in the snapshot"); return
    enabled = set(lines("system", "info", "enabled-units.txt")); new = []
    for f in files_in(base):
        if not os.path.isfile(f): continue
        rel = os.path.relpath(f, base)
        dest = "/etc/systemd/system/" + rel
        if put_root(dest, fill(open(f, errors="replace").read(), rel, cur_root(dest), f)): new.append(rel)
    run(["systemctl", "daemon-reload"], sudo=True, quiet=True)
    units = [os.path.basename(f) for f in glob.glob(base + "/*") if os.path.isfile(f) and os.path.basename(f) in enabled]
    for u in units: run(["systemctl", "enable", "--now", u], sudo=True, check=False, quiet=True)
    ok(f"systemd: {len(new)} file(s) restored, {len(units)} service(s) enabled: {' '.join(units)[:200]}")
    for u in units:
        if not DRY and out(["systemctl", "is-active", u]).strip() not in ("active", "activating") and not u.endswith(".timer"):
            warn(f"{u} didn't start: `systemctl status {u}`")

def s_sharing():
    sc = snap("system", "etc", "samba", "smb.conf")
    if os.path.exists(sc):
        if not installed("samba"): run(["apt-get", "install", "-y", "-q", "samba"], sudo=True, quiet=True)
        if put_root("/etc/samba/smb.conf", fill(open(sc).read(), "smb.conf", cur_root("/etc/samba/smb.conf"), sc)):
            if run(["testparm", "-s"], sudo=True, check=False, quiet=True).returncode == 0:
                run(["systemctl", "restart", "smbd"], sudo=True, check=False, quiet=True); ok("Samba config restored")
            else: warn("restored smb.conf fails `testparm`: check it")
        else: ok("Samba config already matches")
        user = getpass.getuser()
        if "[homes]" in open(sc).read() or re.search(r"valid users\s*=.*\b" + re.escape(user), open(sc).read()):
            pw = VAULT["samba"].get(DEV, {}).get(user)
            if user in out(["pdbedit", "-L"], sudo=True): ok(f"Samba user {user} already has a password")
            elif pw: run(["smbpasswd", "-a", "-s", user], sudo=True, input=f"{pw}\n{pw}\n", check=False, quiet=True); ok(f"Samba password for {user} from the secrets vault")
            elif yesno(f"Set a Samba password for {user} now?"):
                run(["smbpasswd", "-a", user], sudo=True, check=False)
    ex = [f for f in [snap("system", "etc", "exports")] + glob.glob(snap("system", "etc", "exports.d", "*")) if os.path.exists(f)]
    real = [f for f in ex if any(l.strip() and not l.startswith("#") for l in open(f))]
    if real:
        if not installed("nfs-kernel-server"): run(["apt-get", "install", "-y", "-q", "nfs-kernel-server"], sudo=True, quiet=True)
        for f in real: put_root("/etc/" + os.path.relpath(f, snap("system", "etc")), open(f).read())
        run(["exportfs", "-ra"], sudo=True, check=False, quiet=True); ok(f"NFS exports restored ({len(real)} file(s))")
    if not os.path.exists(sc) and not real: ok("no Samba or NFS sharing in the snapshot")

def s_home():
    base = snap("home")
    if not os.path.isdir(base): ok("no home files in the snapshot"); return
    n = 0
    for f in files_in(base):
        if not os.path.isfile(f): continue
        rel = os.path.relpath(f, base); dest = os.path.join(HOME, rel)
        mode = os.stat(f).st_mode & 0o777
        if rel.startswith(".ssh/"): mode = 0o600
        if put_user(dest, fill(open(f, errors="replace").read(), "~/" + rel, cur_user(dest), f), mode): n += 1
    if os.path.isdir(os.path.join(HOME, ".ssh")) and not DRY: os.chmod(os.path.join(HOME, ".ssh"), 0o700)
    ok(f"home: {n} file(s) restored" if n else "home files already match")

def s_docker():
    if not os.path.isdir(snap("compose")): ok("no Docker stack in the snapshot"); return
    rel = (lines("system", "info", "compose-dir.txt") or ["docker"])[0]
    cdir = rel if rel.startswith("/") else os.path.join(HOME, rel)
    n = 0
    for f in files_in(snap("compose")):
        if not os.path.isfile(f): continue
        r = os.path.relpath(f, snap("compose")); dest = os.path.join(cdir, r)
        data = open(f, errors="replace").read()
        if r.endswith(".env") and os.path.exists(dest) and "REDACTED" not in open(dest).read():
            continue                                   # a real .env is already here: keep it
        if put_user(dest, fill(data, r, cur_user(dest), f), 0o600 if r.endswith(".env") else None): n += 1
    ok(f"compose folder {cdir}: {n} file(s) restored" if n else f"compose folder {cdir} already matches")
    adir, bdir = os.path.expanduser(CONF.get("appdata_dir", "")), os.path.expanduser(CONF.get("appdata_backups", ""))
    if adir and bdir:
        if not os.path.isdir(bdir): warn(f"app-data backups folder {bdir} isn't there (mounted?): restore your app data by hand, then `docker compose up -d`")
        else:
            newest = {}
            for f in glob.glob(os.path.join(bdir, "*")):
                m = re.match(r"^(.+?)[-_.]?(\d{4}-?\d{2}-?\d{2}.*)?\.(tar\.gz|tgz|tar\.zst|tar)$", os.path.basename(f))
                if m and (m.group(1) not in newest or os.path.getmtime(f) > os.path.getmtime(newest[m.group(1)])): newest[m.group(1)] = f
            if newest:
                say("  app-data archives found (newest of each):"); [say(f"    {a}: {os.path.basename(f)}") for a, f in sorted(newest.items())]
                if yesno(f"Restore them into {adir}? (existing folders are kept as <name>.before-recover)"):
                    os.makedirs(adir, exist_ok=True)
                    for a, f in sorted(newest.items()):
                        tgt = os.path.join(adir, a)
                        if os.path.exists(tgt): run(["mv", tgt, tgt + ".before-recover"], sudo=True, quiet=True)
                        flag = ["--zstd"] if f.endswith(".zst") else ["-z"] if f.endswith(("gz", "tgz")) else []
                        run(["tar", "-x", *flag, "-p", "-f", f, "-C", adir], sudo=True, check=False)
                        ok(f"{a} restored from {os.path.basename(f)}")
            else: warn(f"no <app>*.tar.gz / .tar.zst archives in {bdir}")
    compose = next((f for f in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml") if os.path.exists(os.path.join(cdir, f))), None)
    if not compose: warn(f"no compose file in {cdir}"); return
    env_file = os.path.join(cdir, ".env")
    if os.path.exists(env_file) and "REDACTED" in open(env_file).read(): warn(f"{env_file} still has REDACTED values: containers using them won't work until you fill them in")
    if yesno(f"Start the Docker stack in {cdir} now (pull + up -d)?"):
        dk = ["docker"] if "docker" in out(["id", "-nG"]).split() and os.access("/var/run/docker.sock", os.W_OK) else ["sudo", "docker"]
        subprocess.run(dk + ["compose", "pull", "-q"], cwd=cdir)
        r = subprocess.run(dk + ["compose", "up", "-d"], cwd=cdir)
        ok("Docker stack started") if r.returncode == 0 else warn(f"`docker compose up -d` failed in {cdir}: see above")

def s_cron():
    want = "\n".join(lines("system", "info", "crontab.txt")).strip()
    if not want: ok("no user crontab in the snapshot"); return
    now = out(["crontab", "-l"])
    want = fill(open(snap("system", "info", "crontab.txt")).read(), "crontab", now, snap("system", "info", "crontab.txt"))
    if now.strip() == want.strip(): ok("crontab already matches"); return
    run(["crontab", "-"], input=want); ok(f"crontab restored ({len([l for l in want.splitlines() if l.strip() and not l.startswith('#')])} job(s))")

def s_health():
    if DRY: note("would run healthcheck.py: network, mounts, services, containers, disks"); return
    import healthcheck as hc
    hc.SPEED, hc.PING = CONF.get("link_speed"), CONF.get("ping", [])
    hc.main_local(socket.gethostname())
    LATER.extend(f"health: {p}" for p in hc.PROBLEMS)
    LATER.extend(f"suggestion: {s}" for s in hc.SUGGEST)
    if not hc.PROBLEMS and not hc.SUGGEST: ok("health: nothing to fix, nothing to improve")
    else: note(f"{len(hc.PROBLEMS)} problem(s), {len(hc.SUGGEST)} suggestion(s): listed again below. Re-check any time: python3 {HERE}/healthcheck.py")

STEPS = [("Check this machine", s_check), ("Updates and packages (+ Docker)", s_packages), ("Names (/etc/hosts)", s_hosts),
         ("Mounts (/etc/fstab, SMB logins)", s_mounts), ("Secret files (from the secrets archive)", s_secret_files), ("System settings (sysctl, apt sources, ssh, timesync, root crontab)", s_system),
         ("Services (custom systemd units)", s_services), ("Sharing (Samba, NFS exports)", s_sharing), ("Home files", s_home),
         ("Docker stack and app data", s_docker), ("Cron jobs", s_cron), ("Health check (with suggestions)", s_health)]
STEP_NO = {fn.__name__: i for i, (_, fn) in enumerate(STEPS, 1)}

# ------------------------------------------------------------------ remote: run on other machines
def remote(names, cfg, devs, args):
    for n in names:
        if n not in devs: sys.exit(f"{n} isn't in {cfg['_path']}")
    for n in sorted(names, key=lambda x: devs[x]["order"]):
        d, s = devs[n], os.path.join(cfg["snapshots"], n)
        if not os.path.isdir(s): sys.exit(f"no snapshot for {n} at {s}: run snapshot.py first")
        t = d["ssh"] or n
        say(f"\n{B}=== {n} ({t}) ==={N}")
        say("  copying this kit and the snapshot over (asks the password if key login isn't set up yet)...")
        dst = "~/server-rebuild"
        subprocess.run(["ssh", t, f"mkdir -p {dst}/snapshots"], check=True)
        files = [os.path.join(HERE, f) for f in ("recover.py", "healthcheck.py", "devices.py", "collect.py", "vault.py", "secrets_archive.py")] + [cfg["_path"]]
        vp = os.path.join(HERE, "secrets.gpg")
        if os.path.exists(vp): files.append(vp)            # encrypted; asked for its passphrase there, removed afterwards
        subprocess.run(["scp", "-q", *files, f"{t}:{dst}/"], check=True)
        if os.path.basename(cfg["_path"]) != "devices.conf": subprocess.run(["ssh", t, f"mv {dst}/{os.path.basename(cfg['_path'])} {dst}/devices.conf"], check=True)
        subprocess.run(["scp", "-q", "-r", s, f"{t}:{dst}/snapshots/"], check=True)
        extra = ["--dry-run"] if args.dry_run else []
        extra += ["--from", str(args.start)] if args.start else []
        extra += ["--only", str(args.only)] if args.only else []
        r = subprocess.run(["ssh", "-t", t, f"python3 {dst}/recover.py --device {n} --snapshots {dst}/snapshots --config {dst}/devices.conf " + " ".join(extra)
                            + f"; rc=$?; rm -f {dst}/secrets.gpg; exit $rc"])
        if r.returncode != 0 and not yesno(f"{n} stopped (exit {r.returncode}). Go on with the next server?", False): sys.exit(r.returncode)

# ------------------------------------------------------------------ main
def main():
    global DRY, DEV, SNAP, CONF
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--device", help="device name (default: this machine's hostname)")
    ap.add_argument("--config", help="devices.conf (default: next to this script)")
    ap.add_argument("--snapshots", help="snapshots folder (default: from devices.conf)")
    ap.add_argument("--remote", nargs="+", metavar="DEVICE", help="rebuild these devices over ssh, from this machine")
    ap.add_argument("--secrets", help="secrets vault from setup.py (default: secrets.gpg next to this script, if there)")
    ap.add_argument("--dry-run", action="store_true", help="show what would be done, change nothing")
    ap.add_argument("--list", action="store_true", help="list the steps and which are done")
    ap.add_argument("--from", dest="start", type=int, help="start at this step")
    ap.add_argument("--only", type=int, help="run only this step (even if done before)")
    a = ap.parse_args()
    DRY = a.dry_run
    global CONF_PATH
    from devices import load
    conf_path = a.config or os.path.join(HERE, "devices.conf")
    CONF_PATH = conf_path
    cfg, devs = load(conf_path) if (os.path.exists(os.path.expanduser(conf_path)) or a.remote) else ({"snapshots": a.snapshots or ""}, {})
    if a.remote: return remote(a.remote, cfg, devs, a)
    DEV = a.device or socket.gethostname()
    CONF = devs.get(DEV, {})
    SNAP = os.path.join(os.path.expanduser(a.snapshots or cfg["snapshots"]), DEV)
    if not os.path.isdir(os.path.join(SNAP, "system")):
        sys.exit(f"no snapshot for '{DEV}' at {SNAP}. Use --device NAME and/or --snapshots PATH.")
    vp = os.path.expanduser(a.secrets or os.path.join(HERE, "secrets.gpg"))
    if os.path.exists(vp):
        import vault
        say(f"Secrets vault: {vp}")
        d = vault.load(vp)[0]
        for k in VAULT: VAULT[k] = {DEV: d.get(k, {}).get(DEV, {})}
        n = sum(len(VAULT[k][DEV]) for k in VAULT)
        say(f"  {n} stored secret(s) for {DEV}" + ("" if n else " (none: run setup.py secrets on the machine with the snapshots)"))
    elif a.secrets: sys.exit(f"no secrets vault at {vp}")
    state_p = os.path.join(HOME, ".local/state/server-rebuild", DEV + ".json")
    state = json.load(open(state_p)) if os.path.exists(state_p) else {"done": {}}
    if a.list:
        for i, (t, _) in enumerate(STEPS, 1): say(f"{i:>3}. {t:<62} {state['done'].get(t, '')}")
        return
    say(f"{B}Rebuilding {DEV} from {SNAP}{N}" + (f"  {Y}(dry run: nothing is changed){N}" if DRY else ""))
    if not DRY:
        run(["sudo", "-v"], change=False)
        import threading
        def keep():
            while True: time.sleep(60); subprocess.run(["sudo", "-n", "-v"], capture_output=True)
        threading.Thread(target=keep, daemon=True).start()
    for i, (title, fn) in enumerate(STEPS, 1):
        if a.only and i != a.only: continue
        if not a.only and a.start and i < a.start: continue
        if not a.only and not DRY and title in state["done"] and i > 1:
            say(f"\n{B}{i}. {title}{N}  (done {state['done'][title]}; --only {i} to redo)"); continue
        say(f"\n{B}{i}. {title}{N}")
        try: fn()
        except Fail as e:
            say(f"  {RD}✗{N} {e}\n\n{RD}Stopped at step {i}.{N} Fix it, then: python3 {os.path.realpath(__file__)} --from {i}" + (f" --device {DEV}" if a.device else "")); sys.exit(1)
        except KeyboardInterrupt:
            say(f"\nInterrupted at step {i}. Continue with: --from {i}"); sys.exit(130)
        if not DRY:
            state["done"][title] = time.strftime("%F %T")
            os.makedirs(os.path.dirname(state_p), exist_ok=True); json.dump(state, open(state_p, "w"), indent=1)
    say(f"\n{B}Done.{N}" + (" (dry run)" if DRY else ""))
    if LATER:
        say(f"{B}Still to do or check:{N}")
        for m in dict.fromkeys(LATER): say(f"  - {m}")

if __name__ == "__main__":
    main()
