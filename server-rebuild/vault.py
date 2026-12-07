"""vault.py – the encrypted secrets file (secrets.gpg) that setup.py fills in and recover.py reads.

It's a JSON document encrypted with gpg (symmetric AES256, your passphrase); it's only ever decrypted in memory.
Layout:
    {"values":  {device: {"<file in snapshot>::<line with REDACTED>::<n>": "the real value", ...}},
     "logins":  {device: {"/etc/credentials/nas": {"username": "...", "password": "...", "domain": ""}}},
     "samba":   {device: {"user": "samba password"}}}
A blanked value is identified by the snapshot file it's in and the text of its line, so it still matches after the
next snapshot as long as that line doesn't change.
"""
import getpass, json, os, re, subprocess

HERE = os.path.dirname(os.path.realpath(__file__))
DEFAULT = os.path.join(HERE, "secrets.gpg")
EMPTY = {"values": {}, "logins": {}, "samba": {}}

def _gpg(args, data, passphrase):
    r, w = os.pipe()
    os.write(w, passphrase.encode() + b"\n"); os.close(w)
    try:
        p = subprocess.run(["gpg", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-fd", str(r), *args],
                           input=data, capture_output=True, pass_fds=(r,))
    finally:
        os.close(r)
    if p.returncode != 0: raise ValueError(p.stderr.decode(errors="replace").strip()[-200:] or "gpg failed")
    return p.stdout

def load(path=None, passphrase=None, create=False):
    """Returns (data, passphrase). Asks for the passphrase if not given (twice when creating a new vault)."""
    path = path or DEFAULT
    if not os.path.exists(path):
        if not create: return None, None
        while True:
            p1 = passphrase or getpass.getpass("  New passphrase for the secrets vault (keep it somewhere safe, e.g. your password manager): ")
            if passphrase or p1 == getpass.getpass("  Same passphrase again: "): break
            print("  They don't match, try again.")
        if len(p1) < 8: print("  (that's a short passphrase: anyone with secrets.gpg can try to guess it)")
        return json.loads(json.dumps(EMPTY)), p1
    for _ in range(3):
        p = passphrase or getpass.getpass(f"  Passphrase for {os.path.basename(path)}: ")
        try:
            d = json.loads(_gpg(["--decrypt"], open(path, "rb").read(), p))
            for k, v in EMPTY.items(): d.setdefault(k, json.loads(json.dumps(v)))
            return d, p
        except ValueError:
            if passphrase: raise
            print("  Wrong passphrase (or the file is damaged).")
    raise SystemExit("couldn't open the secrets vault")

def save(data, passphrase, path=None):
    path = path or DEFAULT
    enc = _gpg(["--symmetric", "--cipher-algo", "AES256", "--output", "-"], json.dumps(data, indent=1).encode(), passphrase)
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(enc)
    os.replace(tmp, path)

def entry_id(rel, line, n):
    return f"{rel}::{' '.join(line.split())}::{n}"

def redacted(snapdir):
    """Every blanked value in one device's snapshot: yields (rel path, line, n-th REDACTED on that line)."""
    for d, _, fs in os.walk(snapdir):
        for f in sorted(fs):
            p = os.path.join(d, f)
            try: text = open(p, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError): continue
            if "REDACTED" not in text: continue
            rel = os.path.relpath(p, snapdir)
            for line in text.splitlines():
                for n in range(line.count("REDACTED")):
                    yield rel, line, n

def logins_needed(snapdir):
    """SMB credentials files the snapshot's fstab refers to (they're never in a snapshot)."""
    f = os.path.join(snapdir, "system", "etc", "fstab")
    if not os.path.exists(f): return []
    out = []
    for l in open(f):
        if l.lstrip().startswith("#"): continue
        for c in re.findall(r"credentials=([^,\s]+)", l):
            if c not in out: out.append(c)
    return out

def samba_users(snapdir):
    """Users that need a Samba password on this device (from smb.conf: [homes] or valid users)."""
    f = os.path.join(snapdir, "system", "etc", "samba", "smb.conf")
    if not os.path.exists(f): return []
    t = open(f).read()
    users = set(u for line in re.findall(r"valid users\s*=\s*(.+)", t) for u in re.split(r"[\s,]+", line) if u and not u.startswith(("@", "%", "+")))
    info = os.path.join(snapdir, "system", "info", "system.txt")
    if "[homes]" in t and os.path.exists(info):
        users |= {l.split(" ", 1)[1].strip() for l in open(info) if l.startswith("user ")}
    return sorted(users)
