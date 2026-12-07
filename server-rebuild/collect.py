#!/usr/bin/env python3
"""collect.py – copy this server's setup into a tar.gz on stdout, with secrets blanked. Runs on the server itself,
as your normal user, no sudo needed (it uses `sudo -n` only for the root crontab, if that works without a password).

    python3 collect.py > snapshot.tar.gz                          # by hand
    python3 collect.py --home "scripts .config/myapp" --compose ~/docker > snap.tar.gz
    (snapshot.py pipes it over ssh to every device in devices.conf: you normally don't run it yourself)

What it copies (only what exists and is readable):
  system/etc/...      fstab, hosts, samba, NFS exports, sysctl.d, modules-load.d, apt sources + keyrings, timesyncd,
                      resolved.conf.d, sshd_config.d, docker daemon.json, custom systemd units and drop-ins
  system/usr/local/   your own scripts in /usr/local/bin and /usr/local/sbin
  system/info/        user crontab, root crontab (if sudo -n works), manually installed packages, snaps, enabled
                      services, network and docker summary
  home/...            the folders/files you list in home_paths (relative to your home)
  compose/            your Docker compose folder: compose files, .env (secret values blanked), small config files
Secrets are blanked before anything leaves the server: values of keys that look like passwords/tokens/keys/webhooks,
passwords in URLs, private keys, fstab password= options. Files named like secrets (credentials, *.key, token...)
are left out entirely. Check the result before you push it anywhere public.
"""
import argparse, io, os, re, shutil, subprocess, sys, tarfile, tempfile, glob, socket

ETC = ["/etc/fstab", "/etc/hosts", "/etc/hostname", "/etc/exports", "/etc/exports.d/*.exports", "/etc/samba/smb.conf",
       "/etc/sysctl.conf", "/etc/sysctl.d/*.conf", "/etc/modules", "/etc/modules-load.d/*.conf", "/etc/nfs.conf",
       "/etc/apt/sources.list.d/*.sources", "/etc/apt/sources.list.d/*.list", "/etc/apt/keyrings/*",
       "/etc/apt/apt.conf.d/20auto-upgrades", "/etc/apt/apt.conf.d/50unattended-upgrades",
       "/etc/systemd/timesyncd.conf", "/etc/systemd/resolved.conf.d/*.conf", "/etc/ssh/sshd_config.d/*.conf",
       "/etc/docker/daemon.json", "/etc/default/grub", "/etc/needrestart/conf.d/*.conf", "/etc/udev/rules.d/*.rules",
       "/usr/local/bin/*", "/usr/local/sbin/*"]
SECRET_NAME = re.compile(r"(^|[._-])(credentials?|secrets?|token|passwd|password|private|id_rsa|id_ed25519|id_ecdsa)([._-]|$)|\.(key|pem|p12|pfx|kdbx)$|^discord(\.url)?$", re.I)
SKIP = re.compile(r"(__pycache__|\.git/|\.log$|\.log\.\d+$|\.pid$|\.lock$|\.bak|\.db$|\.db-|\.sqlite3?$|/cache/|/logs?/|\.tar|\.zip$|\.gz$|\.zst$)", re.I)
SENS_KEY = re.compile(r"(secret|passw|token|api_?key|apikey|(^|_)api$|private_?key|preshared|webhook|credential|auth_?key|client_?secret"
                      r"|^key$|_key$|hash$|salt$|dsn$|notification_?url|(^|_)pin$)", re.I)
_EN = r"[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASS|_API|APIKEY|WEBHOOK|NOTIFICATION_URL|DSN)"
ENV_QUOTED = re.compile(r'"(' + _EN + r')=([^"]*)"')                     # systemd: Environment="TOKEN=a b c"
ENV_INLINE = re.compile(r"(?<![\w\"])(" + _EN + r")=([^\"'\s;]+)")
SHOUTRRR = re.compile(r"\b(discord|slack|telegram|pushover|gotify|ntfy|teams|matrix|pushbullet|rocketchat|zulip|bark|join|ifttt|opsgenie)://[^\s\"']+")
KV = re.compile(r"^(\s*-?\s*[\"']?)([\w.\\/-]+)([\"']?\s*[:=]\s*)(.*?)(\s*)$")
MAX_SIZE = 1_000_000

def literal(v):
    v = v.strip().strip("\"'")
    return bool(v) and not re.fullmatch(r"\d{1,6}|true|false|yes|no|null|none|REDACTED|\{\{.*\}\}|\$\{?.*|[|>][-+]?|[/~].*|<.*>|\.{3}|…", v, re.I)

def blank(text):
    out, pem = [], False
    for line in text.splitlines(keepends=True):
        body, nl = line.rstrip("\n"), "\n" if line.endswith("\n") else ""
        if pem:
            if "-----END" in body: pem = False; out.append("REDACTED (private key)" + nl)
            continue
        if "-----BEGIN" in body and "PRIVATE" in body: pem = True; continue
        m = KV.match(body)
        if m and m.group(4) and not body.lstrip().startswith("#"):
            key = re.split(r"[\\./]", m.group(2))[-1]
            if SENS_KEY.search(key) and literal(m.group(4)):
                q = m.group(4)[0] if m.group(4)[:1] in "\"'" else ""
                body = f"{m.group(1)}{m.group(2)}{m.group(3)}{q}REDACTED{q}{m.group(5)}"
        body = re.sub(r"<(apikey|api_key|password|token|secret)>[^<]+</\1>", r"<\1>REDACTED</\1>", body, flags=re.I)
        body = re.sub(r"((?:https?|ftp|smb|mysql|postgres(?:ql)?|mongodb|redis|amqp)://[^\s:/@]+:)[^\s@/]+@", r"\1REDACTED@", body)
        body = re.sub(r"https://(discord(?:app)?\.com/api/webhooks|hooks\.slack\.com/services)/[\w/-]+", r"https://\1/REDACTED", body)
        body = re.sub(r"(?<=[,\s])(password|pass)=[^,\s]+", r"\1=REDACTED", body)      # fstab / mount options
        body = ENV_QUOTED.sub(lambda m: f'"{m.group(1)}=REDACTED"' if literal(m.group(2)) else m.group(0), body)
        body = ENV_INLINE.sub(lambda m: f"{m.group(1)}=REDACTED" if literal(m.group(2)) else m.group(0), body)   # Environment="TOKEN=..."
        body = SHOUTRRR.sub(lambda m: f"{m.group(1)}://REDACTED", body)          # notification URLs carry their token
        out.append(body + nl)
    return "".join(out)

def add(src, dest, root):
    if not (os.path.isfile(src) and os.access(src, os.R_OK)) or os.path.islink(src) and not os.path.exists(src): return
    if SECRET_NAME.search(os.path.basename(src)) and "/apt/keyrings/" not in src: return
    if SKIP.search(src) or os.path.getsize(src) > MAX_SIZE or re.search(r"/rules\.d/70-snap\.", src): return
    d = os.path.join(root, dest.lstrip("/"))
    os.makedirs(os.path.dirname(d), exist_ok=True)
    data = open(src, "rb").read()
    if b"\0" in data[:4096] and "/apt/keyrings/" not in src: return          # binaries: skip (keyrings are kept)
    if "/apt/keyrings/" not in src:
        try: data = blank(data.decode("utf-8")).encode("utf-8")
        except UnicodeDecodeError: return
    open(d, "wb").write(data); shutil.copymode(src, d)

def add_tree(src, dest, root):
    if os.path.isfile(src): add(src, dest, root); return
    for dp, dns, fns in os.walk(src):
        dns[:] = [x for x in dns if not SKIP.search(x + "/") and x != ".git"]
        for f in fns:
            p = os.path.join(dp, f); add(p, os.path.join(dest, os.path.relpath(p, src)), root)

def sh(cmd):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired): return ""

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--home", default="", help="space-separated files/folders in your home to include")
    ap.add_argument("--compose", default="", help="your Docker compose folder (compose files, .env, small configs)")
    a = ap.parse_args()
    home = os.path.expanduser("~")
    T = tempfile.mkdtemp(); S = os.path.join(T, "system")
    try:
        for pat in ETC:
            for f in glob.glob(pat):
                if not f.startswith("/etc/systemd") or not os.path.islink(f): add(f, f, S)
        for f in glob.glob("/etc/systemd/system/*.service") + glob.glob("/etc/systemd/system/*.timer") + \
                 glob.glob("/etc/systemd/system/*.mount") + glob.glob("/etc/systemd/system/*.d/*.conf"):
            if not os.path.islink(f) and not os.path.basename(f).startswith(("snap.", "snap-")): add(f, f, S)
        I = os.path.join(S, "info"); os.makedirs(I)
        w = lambda n, t: open(os.path.join(I, n), "w").write(t)
        w("crontab.txt", blank(sh(["crontab", "-l"])))
        rc = sh(["sudo", "-n", "crontab", "-l", "-u", "root"])
        if rc: w("root-crontab.txt", blank(rc))
        w("packages-manual.txt", sh(["apt-mark", "showmanual"]))
        w("snaps.txt", "".join(" ".join(l.split()[:1] + l.split()[3:4]) + "\n" for l in sh(["snap", "list"]).splitlines()[1:]))
        w("enabled-units.txt", "".join(l.split()[0] + "\n" for l in sh(["systemctl", "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"]).splitlines() if l.strip()))
        osr = dict(l.split("=", 1) for l in open("/etc/os-release").read().splitlines() if "=" in l)
        w("system.txt", f"hostname {socket.gethostname()}\nuser {os.environ.get('USER', '')}\nos {osr.get('PRETTY_NAME', '').strip(chr(34))}\n"
                        f"kernel {os.uname().release}\nhome {home}\n")
        w("network.txt", "## addresses\n" + sh(["ip", "-br", "addr"]) + "## routes\n" + sh(["ip", "route"]))
        w("docker.txt", sh(["docker", "version", "--format", "client {{.Client.Version}} server {{.Server.Version}}"]) +
                        "## containers\n" + sh(["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Image}}"]))
        for p in a.home.split():
            add_tree(os.path.join(home, p), os.path.join("home", p), T)
        if a.compose:
            c = os.path.expanduser(a.compose)
            if os.path.isdir(c):
                w("compose-dir.txt", os.path.relpath(c, home) if c.startswith(home + "/") else c)
                for dp, dns, fns in os.walk(c):
                    dns[:] = [x for x in dns if not SKIP.search(x + "/") and x != ".git"]
                    for f in fns:
                        p = os.path.join(dp, f)
                        if f == ".env" or f.endswith((".yml", ".yaml", ".env", ".conf", ".toml", ".ini", ".json", ".sh", ".txt", ".md")) or f == "Dockerfile":
                            if f == ".env":       # keep it (blanked) even though the name looks secret-ish
                                dd = os.path.join(T, "compose", os.path.relpath(p, c)); os.makedirs(os.path.dirname(dd), exist_ok=True)
                                open(dd, "w").write(blank(open(p, errors="replace").read()))
                            else: add(p, os.path.join("compose", os.path.relpath(p, c)), T)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for n in sorted(os.listdir(T)): t.add(os.path.join(T, n), arcname=n)
        sys.stdout.buffer.write(buf.getvalue())
    finally:
        shutil.rmtree(T, ignore_errors=True)

if __name__ == "__main__":
    main()
