#!/usr/bin/env python3
"""secrets_archive.py – one encrypted archive of every server's secret files, kept in a primary and alternate places.

    python3 secrets_archive.py setup              # asks for your info: passphrase, where to keep it, which files per server
    python3 secrets_archive.py run                # make the archive now (run it nightly from cron)
    python3 secrets_archive.py list               # the newest archive: where it was found, what's in it
    python3 secrets_archive.py restore web1       # put web1's files back on this machine (asks before writing)
    python3 secrets_archive.py restore web1 --dry-run

Snapshots blank secrets; this keeps the real secret *files* instead: SMB credentials, .env files, API tokens,
webhook files, SSH host keys, WireGuard configs, anything you list. Everything goes into one gpg file (AES256,
your passphrase), decrypted again and checked before it replaces anything, then copied to your primary location
and every alternate (local folders or user@host:path over ssh). Restoring looks in the primary first, then each
alternate in order, so the archive is still there when one place is down.

Files only root can read are read with `sudo -n` (passwordless sudo) if that works, otherwise from a stage folder
that a small root cron job fills: `sudo python3 secrets_archive.py stage --install` on that server sets it up.
Settings live in devices.conf ([archive] section and secret_files per server); `setup` writes them for you.
"""
import argparse, getpass, glob, io, json, os, re, shutil, socket, subprocess, sys, tarfile, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
CONF = os.path.join(HERE, "devices.conf")
STAGE = "~/.cache/secrets-stage"                              # where the root cron job puts root-only files (per server)
G, Y, RD, B, N = ("\033[32m", "\033[33m", "\033[31m", "\033[1m", "\033[0m") if sys.stdout.isatty() else ("",) * 5
ARCH_DEFAULTS = {"passphrase_file": "~/.config/server-rebuild/archive-passphrase", "primary": "", "alternates": "",
                 "history": "~/.local/share/server-rebuild/secrets", "keep_days": "14", "keep_months": "12", "notify_url_file": ""}

def ok(m): print(f"  {G}✓{N} {m}")
def warn(m): print(f"  {Y}!{N} {m}")
def ask(q, default=""):
    a = input(f"  {q}" + (f" [{default}]" if default else "") + ": ").strip()
    return a or default
def yesno(q, default=True):
    a = input(f"  {q} [{'Y/n' if default else 'y/N'}] ").strip().lower()
    return default if not a else a.startswith("y")

# ------------------------------------------------------------------ config
def load_archive_conf(path=None):
    import configparser
    path = os.path.expanduser(path or CONF)
    cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"), interpolation=None)
    cp.read(path)
    a = {**ARCH_DEFAULTS, **(dict(cp["archive"]) if cp.has_section("archive") else {})}
    a["locations"] = [x for x in [a["primary"]] + a["alternates"].split() if x]
    return a

def is_remote(loc): return bool(re.match(r"^[^/~][^:]*:", loc))

# ------------------------------------------------------------------ gpg
def gpg(args, data, passphrase):
    r, w = os.pipe(); os.write(w, passphrase.encode() + b"\n"); os.close(w)
    try:
        p = subprocess.run(["gpg", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-fd", str(r), *args],
                           input=data, capture_output=True, pass_fds=(r,))
    finally: os.close(r)
    if p.returncode: raise ValueError(p.stderr.decode(errors="replace").strip()[-200:] or "gpg failed")
    return p.stdout

def passphrase(a, ask_if_missing=True):
    pf = os.path.expanduser(a["passphrase_file"])
    if os.path.exists(pf): return open(pf).read().strip()
    if not ask_if_missing: raise SystemExit(f"no passphrase file at {pf}: run setup, or create it (mode 600)")
    return getpass.getpass("  Passphrase of the secrets archive (hidden): ")

# ------------------------------------------------------------------ collect (runs on each server)
COLLECT = r'''
import io, os, subprocess, sys, tarfile, json
paths, stage = json.loads(sys.argv[1]), os.path.expanduser(sys.argv[2])
home = os.path.expanduser("~")
buf = io.BytesIO(); missing, unreadable = [], []
with tarfile.open(fileobj=buf, mode="w") as t:
    def add(name, data):
        ti = tarfile.TarInfo(name.lstrip("/")); ti.size = len(data); ti.mode = 0o600; t.addfile(ti, io.BytesIO(data))
    import glob
    for p in paths:
        full = os.path.expanduser(p)
        hits = glob.glob(full) or ([full] if os.path.exists(full) else [])
        if not hits:                                    # not visible to us (root-only folder): the stage copy has it
            st = glob.glob(os.path.join(stage, full.lstrip("/")))
            if st: hits = ["/" + os.path.relpath(x, stage) for x in st]
            elif full.startswith(("/etc/", "/root/")) and not os.access(os.path.dirname(full), os.R_OK): unreadable.append(p); continue
            else: missing.append(p); continue
        for f in hits:
            if os.path.isdir(f): continue
            data = None
            try: data = open(f, "rb").read()
            except OSError:
                r = subprocess.run(["sudo", "-n", "cat", f], capture_output=True)
                if r.returncode == 0: data = r.stdout
                elif os.path.exists(os.path.join(stage, f.lstrip("/"))): data = open(os.path.join(stage, f.lstrip("/")), "rb").read()
            if data is None: unreadable.append(f); continue
            name = "home/" + os.path.relpath(f, home) if f.startswith(home + "/") else "system" + f
            add(name, data)
sys.stdout.buffer.write(json.dumps({"missing": missing, "unreadable": unreadable}).encode() + b"\n" + buf.getvalue())
'''

def collect(name, d, paths):
    me = socket.gethostname()
    local = d.get("ssh", "") in ("", "local", "localhost", me)
    arg = json.dumps(paths)
    cmd = [sys.executable, "-", arg, STAGE] if local else \
          ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", d["ssh"], "python3", "-", "'" + arg.replace("'", "'\\''") + "'", STAGE]
    r = subprocess.run(cmd, input=COLLECT.encode(), capture_output=True, timeout=300)
    if r.returncode: raise RuntimeError(r.stderr.decode(errors="replace").strip()[-200:] or f"exit {r.returncode}")
    head, _, body = r.stdout.partition(b"\n")
    return json.loads(head), body

def device_paths(d):
    paths = d.get("secret_files", "").split()
    cdir = d.get("compose_dir", "")
    if cdir: paths.append(os.path.join(cdir, ".env"))            # the real .env (snapshots only keep a blanked one)
    return list(dict.fromkeys(paths))

# ------------------------------------------------------------------ run
def cmd_run(args):
    from devices import load
    cfg, devs = load(args.config)
    a = load_archive_conf(args.config)
    if not a["locations"]: sys.exit("no primary location set: run python3 secrets_archive.py setup")
    pw = passphrase(a, ask_if_missing=sys.stdin.isatty())
    errors, buf, index = [], io.BytesIO(), [f"# secrets archive {time.strftime('%F %T')} – files per server (values are in the files)"]
    with tarfile.open(fileobj=buf, mode="w") as out:
        for name, d in devs.items():
            paths = device_paths(d)
            if not paths: continue
            try:
                info, tar = collect(name, d, paths)
                n = 0
                with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                    for m in t.getmembers():
                        data = t.extractfile(m).read(); m.name = f"{name}/{m.name}"; out.addfile(m, io.BytesIO(data))
                        index.append(f"{name}  {m.name[len(name) + 1:]}  ({len(data)} bytes)"); n += 1
                print(f"✓ {name}: {n} file(s)")
                for p in info["unreadable"]:
                    errors.append(f"{name}: can't read {p} (root-only: allow `sudo -n`, or `sudo python3 secrets_archive.py stage --install` there)")
                for p in info["missing"]: print(f"  · {name}: {p} doesn't exist (skipped)")
            except Exception as e:
                errors.append(f"{name}: {e}")
        idx = ("\n".join(index) + "\n").encode()
        ti = tarfile.TarInfo("INDEX.txt"); ti.size = len(idx); ti.mode = 0o600; out.addfile(ti, io.BytesIO(idx))
    raw = buf.getvalue()
    enc = gpg(["--symmetric", "--cipher-algo", "AES256", "--output", "-"], raw, pw)
    if gpg(["--decrypt"], enc, pw) != raw: sys.exit("✗ the new archive didn't decrypt back to the same content: nothing replaced")
    hist = os.path.expanduser(a["history"]); os.makedirs(hist, mode=0o700, exist_ok=True)
    f = os.path.join(hist, f"secrets-{time.strftime('%F')}.tar.gpg")
    fd = os.open(f + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh: fh.write(enc)
    os.replace(f + ".part", f)
    prune(hist, int(a["keep_days"]), int(a["keep_months"]))
    print(f"✓ {f} ({len(enc)} bytes, {len(index) - 1} files, decrypt check ok)")
    for i, loc in enumerate(a["locations"]):
        label = "primary" if i == 0 else f"alternate {i}"
        dest = loc.rstrip("/") + "/"
        cmd = ["rsync", "-rlt", "--mkpath", "--chmod=D700,F600", "--delete"] + (["-e", "ssh -o BatchMode=yes -o ConnectTimeout=30 -o StrictHostKeyChecking=accept-new"] if is_remote(loc) else []) + [hist + "/", dest]
        if not is_remote(loc): os.makedirs(os.path.expanduser(loc), mode=0o700, exist_ok=True); cmd[-1] = os.path.expanduser(dest)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if r.returncode: errors.append(f"copy to {label} {loc}: rsync {r.returncode} {r.stderr.strip()[-150:]}"); continue
        if is_remote(loc):                                  # rsync --mkpath leaves new folders at the default 775
            host, rpath = loc.split(":", 1)
            subprocess.run(["ssh", "-o", "BatchMode=yes", host, f"chmod 700 {rpath.rstrip('/')!r}"], capture_output=True, timeout=60)
        print(f"✓ copied to {label}: {loc}")
    if errors:
        for e in errors: print(f"✗ {e}")
        notify(a, "❌ secrets archive problem\n" + "\n".join(errors))
        sys.exit(1)

def prune(hist, keep_days, keep_months):
    fs = sorted(glob.glob(os.path.join(hist, "secrets-*.tar.gpg")), reverse=True)
    keep, months = set(fs[:keep_days]), {}
    for f in fs: months.setdefault(os.path.basename(f)[8:15], f)
    keep |= set(list(months.values())[:keep_months])
    for f in fs:
        if f not in keep: os.remove(f)

def notify(a, msg):
    f = os.path.expanduser(a.get("notify_url_file") or "")
    if not f or not os.path.exists(f): return
    import urllib.request
    try:
        url = open(f).read().strip()
        urllib.request.urlopen(urllib.request.Request(url, method="POST", headers={"Content-Type": "application/json", "User-Agent": "server-rebuild"},
                               data=json.dumps({"content": msg[:1900], "text": msg[:1900]}).encode()), timeout=30)
    except Exception as e: print(f"  (notification failed: {e})")

# ------------------------------------------------------------------ find + restore
def find_newest(a, quiet=False):
    """Newest archive from the primary, else each alternate in order. Returns (local file, where) or (None, None).
    Remote copies go to a private temp folder; the caller deletes it (cleanup())."""
    for i, loc in enumerate(a["locations"]):
        label = "primary" if i == 0 else f"alternate {i}"
        if not is_remote(loc):
            fs = sorted(glob.glob(os.path.join(os.path.expanduser(loc), "secrets-*.tar.gpg")))
            if fs: return fs[-1], f"{label} ({loc})"
            if not quiet: warn(f"{label} {loc}: no archive there (not mounted?)")
            continue
        tmp = tempfile.mkdtemp(prefix="secrets-archive-")
        host, path = loc.split(":", 1)
        if not quiet: print(f"  · trying {label} {loc} (asks that machine's password if there's no ssh key yet)")
        r = subprocess.run(["scp", "-q", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=20",
                            f"{host}:{path.rstrip('/')}/secrets-*.tar.gpg", tmp + "/"], capture_output=quiet)
        fs = sorted(glob.glob(os.path.join(tmp, "secrets-*.tar.gpg")))
        if r.returncode == 0 and fs:
            for f in fs[:-1]: os.remove(f)
            return fs[-1], f"{label} ({loc})"
        shutil.rmtree(tmp, ignore_errors=True)
        if not quiet: warn(f"{label} {loc}: couldn't get it (scp exit {r.returncode})")
    return None, None

def cleanup(f):
    if f and os.path.basename(os.path.dirname(f)).startswith("secrets-archive-"): shutil.rmtree(os.path.dirname(f), ignore_errors=True)

def open_archive(a, pw=None):
    f, where = find_newest(a)
    if not f: raise SystemExit("no secrets archive found in the primary or any alternate")
    try:
        pw = pw or (passphrase(a) if os.path.exists(os.path.expanduser(a["passphrase_file"])) else getpass.getpass("  Passphrase of the secrets archive (hidden): "))
        raw = gpg(["--decrypt"], open(f, "rb").read(), pw)
    finally: cleanup(f)
    ok(f"{os.path.basename(f)} from the {where}")
    return tarfile.open(fileobj=io.BytesIO(raw))

def restore_files(t, device, apply, say=print, sudo_ok=True):
    """Put device's files back. Home files go to this user's home; system files via sudo. Existing different files are
    kept as .before-restore. Returns the number of files written (or that would be)."""
    home, n = os.path.expanduser("~"), 0
    for m in t.getmembers():
        if not m.isfile() or not m.name.startswith(device + "/"): continue
        rel = m.name[len(device) + 1:]; data = t.extractfile(m).read()
        dest = os.path.join(home, rel[5:]) if rel.startswith("home/") else rel[len("system"):] if rel.startswith("system/") else None
        if not dest: continue
        cur = None
        try: cur = open(dest, "rb").read()
        except OSError:
            if rel.startswith("system/") and os.path.exists(dest):
                r = subprocess.run(["sudo", "-n" if not apply else "-p", *([] if not apply else ["  sudo password: "]), "cat", dest], capture_output=True)
                cur = r.stdout if r.returncode == 0 else None
        if cur == data: continue
        n += 1
        if not apply: say(f"  would write {dest}" + (" (replaces a different file)" if cur is not None else "")); continue
        if rel.startswith("home/"):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if cur is not None: shutil.copy2(dest, dest + ".before-restore")
            fd = os.open(dest + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as fh: fh.write(data)
            os.replace(dest + ".part", dest)
        else:
            if cur is not None: subprocess.run(["sudo", "cp", "-a", dest, dest + ".before-restore"], check=True)
            mode = "644" if dest.endswith(".pub") else "600"
            subprocess.run(["sudo", "install", "-D", "-m", mode, "/dev/stdin", dest], input=data, check=True)
        say(f"  ✓ {dest}")
    return n

def cmd_list(args):
    a = load_archive_conf(args.config)
    t = open_archive(a)
    per = {}
    for m in t.getmembers():
        if m.isfile() and "/" in m.name: per.setdefault(m.name.split("/")[0], []).append(m.name.split("/", 1)[1])
    for d, fs in sorted(per.items()):
        print(f"{B}{d}{N}: {len(fs)} file(s)")
        for f in fs: print(f"    {f}")

def cmd_restore(args):
    a = load_archive_conf(args.config)
    t = open_archive(a)
    n = restore_files(t, args.device, apply=False)
    if not n: ok(f"{args.device}: every file is already in place"); return
    if args.dry_run: return
    if yesno(f"Write these {n} file(s)?"): restore_files(t, args.device, apply=True)

# ------------------------------------------------------------------ stage (root cron for root-only files)
def cmd_stage(args):
    if os.geteuid() != 0: sys.exit("run with sudo: sudo python3 secrets_archive.py stage --install")
    user = os.environ.get("SUDO_USER") or sys.exit("run it with sudo from your normal user")
    home = os.path.expanduser(f"~{user}")
    if args.uninstall:
        for f in ("/etc/cron.d/secrets-stage", "/usr/local/sbin/secrets-stage", "/etc/secrets-stage.list"):
            if os.path.exists(f): os.remove(f)
        shutil.rmtree(os.path.join(home, ".cache/secrets-stage"), ignore_errors=True); print("removed"); return
    paths = args.paths or []
    if not paths:
        print("Root-only files to stage (absolute paths or globs, space separated), e.g. /etc/samba/credentials/* /etc/ssh/ssh_host_*_key")
        paths = input("  paths: ").split()
    open("/etc/secrets-stage.list", "w").write("\n".join(paths) + "\n"); os.chmod("/etc/secrets-stage.list", 0o600)
    script = f"""#!/bin/sh
# secrets-stage (server-rebuild): copies root-only secret files for {user}'s nightly secrets archive. List: /etc/secrets-stage.list
D={home}/.cache/secrets-stage; rm -rf "$D"; install -d -m 700 -o {user} -g {user} "$D"
while read -r p; do for f in $p; do [ -f "$f" ] && install -D -m 600 -o {user} -g {user} "$f" "$D$f"; done; done < /etc/secrets-stage.list
chown -R {user}:{user} "$D"; find "$D" -type d -exec chmod 700 {{}} +
"""
    open("/usr/local/sbin/secrets-stage", "w").write(script); os.chmod("/usr/local/sbin/secrets-stage", 0o750)
    open("/etc/cron.d/secrets-stage", "w").write(f"# copies root-only secret files for the secrets archive (server-rebuild)\n{args.time.split(':')[1]} {args.time.split(':')[0]} * * * root /usr/local/sbin/secrets-stage\n")
    subprocess.run(["/usr/local/sbin/secrets-stage"], check=True)
    print(f"✓ installed: root copies {len(paths)} path(s) to {home}/.cache/secrets-stage every day at {args.time} (run the archive after that). Undo: --uninstall")

# ------------------------------------------------------------------ setup (prompts for the user's own info)
SCAN = r'''
import glob, os, re, json, subprocess
home = os.path.expanduser("~")
pats = ["/etc/samba/credentials/*", "/etc/*credentials*", "/etc/ssh/ssh_host_*_key", "/etc/ssh/ssh_host_*_key.pub", "/etc/wireguard/*.conf",
        "/etc/nut/upsd.users", "/etc/ddclient.conf", "/root/.ssh/authorized_keys",
        home + "/.config/*/token", home + "/.config/*/*token*", home + "/.config/*/*secret*", home + "/.config/*/discord*", home + "/.config/*/webhook*",
        home + "/.config/*/*.key", home + "/.config/*/credentials*", home + "/.config/*/passphrase", home + "/.ssh/config", home + "/.ssh/authorized_keys"]
found = []
for p in pats:
    for f in glob.glob(p):
        if os.path.isfile(f) or (os.path.exists(f) and not os.access(f, os.R_OK)): found.append(f.replace(home, "~", 1))
for d in glob.glob(home + "/*/") + glob.glob(home + "/*/*/"):
    if os.path.exists(d + ".env"): found.append((d + ".env").replace(home, "~", 1))
print(json.dumps(sorted(set(found))))
'''

def cmd_setup(args):
    import configparser
    from devices import load
    path = os.path.expanduser(args.config or CONF)
    if not os.path.exists(path): sys.exit(f"no devices.conf yet: run python3 setup.py config first (it lists your servers)")
    cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"), interpolation=None); cp.read(path)
    if not cp.has_section("archive"): cp.add_section("archive")
    s = cp["archive"]
    print(f"{B}Secrets archive setup{N} (Enter keeps the value in brackets)\n")
    print(f"{B}1. Passphrase{N}: encrypts the archive. The nightly run reads it from a file on this machine (mode 600);")
    print("   also keep it in your password manager: without it no copy of the archive can be opened.")
    pf = ask("passphrase file", s.get("passphrase_file", ARCH_DEFAULTS["passphrase_file"])); s["passphrase_file"] = pf
    pfx = os.path.expanduser(pf)
    if not os.path.exists(pfx) or yesno("A passphrase is already stored. Change it? (old archives keep the old one)", False):
        while True:
            p1 = getpass.getpass("  new passphrase (hidden, 12+ characters): ")
            if len(p1) >= 12 and p1 == getpass.getpass("  again: "): break
            print("  too short or didn't match, try again")
        os.makedirs(os.path.dirname(pfx), mode=0o700, exist_ok=True)
        fd = os.open(pfx, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh: fh.write(p1 + "\n")
        ok(f"saved in {pf} (600)")
    print(f"\n{B}2. Where to keep it{N}: a primary and up to two alternates. Each is a local folder (e.g. a NAS mount) or")
    print("   user@address:path on another machine (use the address, not an ssh alias, so a freshly rebuilt server can")
    print("   reach it too). Put at least one alternate off-site (a VPS, a friend's server): it's encrypted.")
    s["primary"] = ask("primary", s.get("primary", "/mnt/nas/backups/secrets"))
    alts = s.get("alternates", "").split()
    a1 = ask("alternate 1 (empty = none)", alts[0] if alts else "")
    a2 = ask("alternate 2 (empty = none)", alts[1] if len(alts) > 1 else "") if a1 else ""
    s["alternates"] = " ".join(x for x in (a1, a2) if x)
    for loc in [s["primary"]] + s["alternates"].split():
        if is_remote(loc):
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", loc.split(":")[0], "true"], capture_output=True)
            ok(f"{loc}: reachable") if r.returncode == 0 else warn(f"{loc}: can't log in without a password from here: `ssh-copy-id {loc.split(':')[0]}`")
        elif not os.path.isdir(os.path.dirname(os.path.expanduser(loc.rstrip("/")))): warn(f"{loc}: its parent folder doesn't exist (not mounted?)")
    s["keep_days"] = ask("keep daily archives for how many days", s.get("keep_days", "14"))
    s["keep_months"] = ask("and one per month for how many months", s.get("keep_months", "12"))
    nf = ask("optional: file holding a webhook URL (Discord/Slack style) to post failures to", s.get("notify_url_file", ""))
    if nf: s["notify_url_file"] = nf
    elif "notify_url_file" in s: s.pop("notify_url_file")
    print(f"\n{B}3. Which files, per server{N}: it scans each one for likely secret files; edit the list.")
    print("   (Each server's Docker .env is always included when compose_dir is set.)")
    _, devs = load(path)
    for name, d in devs.items():
        local = d["ssh"] in ("", "local", "localhost", socket.gethostname())
        cmd = [sys.executable, "-"] if local else ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", d["ssh"], "python3", "-"]
        r = subprocess.run(cmd, input=SCAN, capture_output=True, text=True, timeout=60)
        found = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else []
        cur = cp[name].get("secret_files", "")
        cdir_env = os.path.join(d.get("compose_dir", ""), ".env") if d.get("compose_dir") else None
        found = [f for f in found if f != cdir_env]
        print(f"\n  {B}{name}{N}" + ("" if r.returncode == 0 else f" (couldn't scan: {r.stderr.strip()[-100:]})"))
        if found: print("    found: " + "\n           ".join(found))
        cp[name]["secret_files"] = ask("files to keep (space separated)", cur or " ".join(found))
        root = [f for f in cp[name]["secret_files"].split() if f.startswith(("/etc", "/root"))]
        if root: print(f"    root-only ones ({len(root)}) need, on {name}: passwordless `sudo -n`, or once:\n"
                       f"      sudo python3 secrets_archive.py stage --install {' '.join(root)}")
    with open(path, "w") as f: cp.write(f)
    os.chmod(path, 0o600)
    print(f"\n{G}✓{N} saved in {path}. Test it: python3 secrets_archive.py run, then python3 secrets_archive.py list")
    print("  Nightly (crontab -e):  55 23 * * * cd " + HERE + " && python3 secrets_archive.py run >> secrets-archive.log 2>&1")

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", help="devices.conf (default: next to this script)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="your passphrase, locations and files (asks)")
    sub.add_parser("run", help="make the archive and copy it everywhere")
    sub.add_parser("list", help="newest archive: where it came from, what's in it")
    r = sub.add_parser("restore", help="put one server's files back on this machine"); r.add_argument("device"); r.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("stage", help="(with sudo, on a server) root cron that copies root-only files for the archive")
    s.add_argument("paths", nargs="*"); s.add_argument("--install", action="store_true"); s.add_argument("--uninstall", action="store_true")
    s.add_argument("--time", default="23:40", help="HH:MM, before the archive runs (default 23:40)")
    a = ap.parse_args()
    if a.cmd != "stage" and not shutil.which("gpg"): sys.exit("gpg isn't installed: sudo apt install gnupg")
    {"setup": cmd_setup, "run": cmd_run, "list": cmd_list, "restore": cmd_restore, "stage": cmd_stage}[a.cmd](a)

if __name__ == "__main__":
    main()
