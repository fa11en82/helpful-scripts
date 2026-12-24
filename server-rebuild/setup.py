#!/usr/bin/env python3
"""setup.py – fill in everything that's specific to your systems, so snapshots and rebuilds just work.

    python3 setup.py                  # walks you through what's still missing (config, then secrets)
    python3 setup.py config           # create or update devices.conf by answering questions (looks at each server)
    python3 setup.py secrets          # fill in the values snapshots blanked, SMB logins and Samba passwords
    python3 setup.py secrets web1     # only for these servers
    python3 setup.py secrets --all    # ask again for values already stored, too
    python3 setup.py status           # what's still missing per server (names only, never values)

Secrets go into secrets.gpg next to this script: encrypted with gpg (AES256) and a passphrase you choose; they're
only decrypted in memory. recover.py uses it automatically (it asks for the passphrase once), so a rebuild doesn't
stop to ask for every password. Keep the passphrase in your password manager: without it the vault can't be opened.
devices.conf and secrets.gpg are git-ignored, so they can't be committed to this repo by accident.
"""
import argparse, configparser, getpass, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import vault
CONF = os.path.join(HERE, "devices.conf")
B, G, Y, N = ("\033[1m", "\033[32m", "\033[33m", "\033[0m") if sys.stdout.isatty() else ("",) * 4

def ask(q, default=""):
    a = input(f"  {q}" + (f" [{default}]" if default else "") + ": ").strip()
    return a or default
def yesno(q, default=True):
    a = input(f"  {q} [{'Y/n' if default else 'y/N'}] ").strip().lower()
    return default if not a else a.startswith("y")

# ------------------------------------------------------------------ config
PROBE = r'''
import glob, json, os, re, subprocess
home = os.path.expanduser("~")
def sh(c):
    try: return subprocess.run(c, capture_output=True, text=True, timeout=30).stdout
    except Exception: return ""
r = {"hostname": os.uname().nodename, "user": os.environ.get("USER", ""), "home": home}
dev = (re.search(r"dev (\S+)", sh(["ip", "route", "show", "default"])) or [None, None])[1]
try: r["speed"] = open(f"/sys/class/net/{dev}/speed").read().strip()
except Exception: r["speed"] = ""
servers = []
for l in open("/etc/fstab"):
    f = l.split()
    if len(f) > 2 and not l.startswith("#") and f[2] in ("nfs", "nfs4", "cifs", "smb3"):
        s = f[0].lstrip("/").split(":")[0].split("/")[0]
        if s not in servers: servers.append(s)
r["mount_servers"] = servers
comp = []
try:
    for p in json.loads(sh(["docker", "compose", "ls", "-a", "--format", "json"]) or "[]"):
        for cf in p.get("ConfigFiles", "").split(","):
            d = os.path.dirname(cf.strip())
            if d and d not in comp: comp.append(d)
except Exception: pass
for pat in ("~/docker", "~/stacks/*", "~/scripts/docker", "~/compose", "~/*/docker-compose.y*ml", "~/*/compose.y*ml"):
    for m in glob.glob(os.path.expanduser(pat)):
        d = m if os.path.isdir(m) else os.path.dirname(m)
        if any(os.path.exists(os.path.join(d, n)) for n in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")) and d not in comp: comp.append(d)
r["compose"] = comp
paths = []
for d in comp:
    env = {}
    if os.path.exists(os.path.join(d, ".env")):
        for l in open(os.path.join(d, ".env"), errors="replace"):
            m = re.match(r"^\s*([A-Za-z_]\w*)\s*=\s*['\"]?([^'\"\n]*)", l)
            if m: env[m.group(1)] = m.group(2).strip()
    for n in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        p = os.path.join(d, n)
        if not os.path.exists(p): continue
        for m in re.finditer(r"^\s*-\s*['\"]?([^:'\"\s]+):/", open(p).read(), re.M):
            hp = re.sub(r"\$\{?(\w+)\}?", lambda v: env.get(v.group(1), os.environ.get(v.group(1), "")), m.group(1))
            hp = hp.replace("~", home, 1) if hp.startswith("~") else hp
            hp = os.path.normpath(os.path.join(d, hp)) if hp.startswith(".") else hp
            if hp.startswith(home + "/"): paths.append(hp)
# app data folder = the highest folder below home that holds 2+ different app folders used as volumes
kids = {}
for hp in paths:
    parts = os.path.relpath(hp, home).split(os.sep)
    for i in range(1, len(parts)):
        kids.setdefault(os.path.join(home, *parts[:i]), set()).add(parts[i])
best = [k for k, v in kids.items() if len(v) >= 2]
r["appdata"] = min(best, key=lambda k: k.count(os.sep)) if best else ""
cands = []
for name in sorted(os.listdir(home)):
    p = os.path.join(home, name)
    if name.startswith(".") or not os.path.isdir(p) or name in ("snap", "Downloads", "Videos", "Music", "Pictures", "media", "go", "node_modules"): continue
    size = 0
    for dp, dn, fn in os.walk(p):
        dn[:] = [x for x in dn if x not in (".git", "node_modules", "__pycache__")]
        size += sum(os.path.getsize(os.path.join(dp, f)) for f in fn if os.path.isfile(os.path.join(dp, f)))
        if size > 200_000_000: break
    cands.append([name, size])
for name in (".ssh/config", ".ssh/authorized_keys", ".bashrc", ".bash_aliases", ".profile", ".gitconfig"):
    if os.path.exists(os.path.join(home, name)): cands.append([name, os.path.getsize(os.path.join(home, name))])
for p in sorted(glob.glob(os.path.join(home, ".config", "*"))):
    if os.path.basename(p) not in ("htop", "fastfetch", "procps", "pulse", "dconf", "ibus", "gtk-3.0", "systemd", "configstore", "go"):
        cands.append([os.path.relpath(p, home), 0])
r["home_candidates"] = cands
print(json.dumps(r))
'''

def probe(target):
    import json
    cmd = [sys.executable, "-"] if target in ("local", "") else ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", target, "python3", "-"]
    r = subprocess.run(cmd, input=PROBE, capture_output=True, text=True, timeout=120)
    if r.returncode != 0: return None, (r.stderr.strip() or f"exit {r.returncode}")[-200:]
    return json.loads(r.stdout), ""

def human(n): return f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB" if n >= 1e3 else f"{n} B"

def cmd_config(_a):
    cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"), interpolation=None)
    if os.path.exists(CONF): cp.read(CONF); print(f"{B}Updating {CONF}{N} (Enter keeps the value in brackets)")
    else: print(f"{B}Creating {CONF}{N} (Enter takes the value in brackets)")
    if not cp.has_section("defaults"): cp.add_section("defaults")
    d = cp["defaults"]
    print(f"\n{B}Where snapshots go{N}")
    d["snapshots"] = ask("snapshots folder (make it a private git repo for history)", d.get("snapshots", "~/server-snapshots"))
    d["git_push"] = "yes" if yesno("push it to its git remote after each snapshot?", d.get("git_push", "no") == "yes") else "no"
    names = [s for s in cp.sections() if s != "defaults"]
    if names: print(f"\nServers already in the config: {', '.join(names)}")
    while True:
        print()
        if names and not yesno("Add another server?", False):
            if not yesno("Review or change an existing server?", False): break
            name = ask(f"which one ({', '.join(names)})")
            if name not in names: continue
        else:
            name = ask("server name (its hostname)")
            if not name: break
        if not cp.has_section(name): cp.add_section(name)
        s = cp[name]
        target = ask("how to reach it: 'local' (this machine), an ssh alias, or user@address", s.get("ssh", "local" if name == os.uname().nodename else name))
        s["ssh"] = target
        info, err = probe(target)
        if info is None and target != "local":
            print(f"  {Y}!{N} can't log in to {target} without a password: {err}")
            if shutil.which("ssh-copy-id") and yesno(f"Set up key login now (ssh-copy-id {target}, asks its password once)?"):
                if not os.path.exists(os.path.expanduser("~/.ssh/id_ed25519.pub")):
                    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", os.path.expanduser("~/.ssh/id_ed25519")])
                subprocess.run(["ssh-copy-id", "-o", "StrictHostKeyChecking=accept-new", target])
                info, err = probe(target)
        if info is None:
            print(f"  {Y}!{N} couldn't look at {name} ({err}): fill in the rest by hand"); info = {}
        else:
            print(f"  {G}✓{N} {info['hostname']}, user {info['user']}, link {info['speed'] or '?'} Mb/s")
            if info["hostname"] != name: print(f"  {Y}!{N} its hostname is '{info['hostname']}': recover.py matches on the hostname, so name the section '{info['hostname']}' (or set it on the server)")
        comp = info.get("compose", [])
        cur = s.get("compose_dir", "")
        if comp: print(f"  Docker compose folders found: {', '.join(comp)}")
        hm = info.get("home", "")
        default_c = cur or (comp[0].replace(hm, "~", 1) if comp else "")
        s["compose_dir"] = ask("its Docker compose folder (empty = none)", default_c)
        cands = info.get("home_candidates", [])
        if cands:
            print("  Folders and files in its home (size):")
            for n_, size in cands: print(f"    {n_:<32} {human(size) if size else ''}")
        suggest = s.get("home_paths", "") or " ".join(n_ for n_, size in cands if (size < 50_000_000) and (n_.startswith((".ssh/", ".bash", ".profile", ".gitconfig")) or n_ in ("scripts", "bin", "configs")))
        s["home_paths"] = ask("which to keep in snapshots (space separated; keep big data out, back it up separately)", suggest)
        s["appdata_dir"] = ask("where its apps keep their data (for restoring app backups; empty = skip)", s.get("appdata_dir", "") or (info.get("appdata", "").replace(hm, "~", 1) if info.get("appdata") else ""))
        if s["appdata_dir"]:
            s["appdata_backups"] = ask("folder with backups of that data as <app>*.tar.gz/.tar.zst (empty = none)", s.get("appdata_backups", ""))
        sp = info.get("speed", "")
        s["link_speed"] = ask("expected link speed in Mb/s (health check; empty = don't check)", s.get("link_speed", "") or (sp if sp.isdigit() and int(sp) > 0 else ""))
        s["ping"] = ask("hosts the health check should ping (NAS, other servers)", s.get("ping", "") or " ".join(info.get("mount_servers", [])))
        s["order"] = ask("rebuild order (lower = first; servers others mount from go first)", s.get("order", "50"))
        for k in list(s.keys()):
            if s[k] == "" and k not in ("compose_dir",): s.pop(k)
        if name not in names: names.append(name)
    with open(CONF, "w") as f:
        f.write("# devices.conf – written by setup.py; every option is explained in devices.conf.example\n\n")
        cp.write(f)
    os.chmod(CONF, 0o600)
    print(f"\n{G}✓{N} saved {CONF}. Next: python3 snapshot.py, then python3 setup.py secrets")

# ------------------------------------------------------------------ secrets
def load_conf():
    from devices import load
    if not os.path.exists(CONF): sys.exit("no devices.conf yet: run python3 setup.py config first")
    return load(CONF)

def show(line, n):
    i, k = -1, 0
    for _ in range(n + 1): i = line.find("REDACTED", i + 1)
    shown = line[:i] + "▒▒▒" + line[i + 8:]
    return " ".join(shown.replace("REDACTED", "…").split())[:120]

def cmd_secrets(a):
    cfg, devs = load_conf()
    names = a.devices or list(devs)
    data, pw = vault.load(create=True)
    print(f"{B}Secrets for {', '.join(names)}{N}: type the value (hidden), Enter = skip"
          + (", '-' = remove a stored one" if not a.all else "") + ". Saved after each server.")
    for name in names:
        snapdir = os.path.join(cfg["snapshots"], name)
        if not os.path.isdir(snapdir): print(f"\n{Y}!{N} {name}: no snapshot yet (python3 snapshot.py {name}): skipped"); continue
        vals = data["values"].setdefault(name, {})
        logins = data["logins"].setdefault(name, {})
        samba = data["samba"].setdefault(name, {})
        print(f"\n{B}== {name}{N}")
        seen, asked = set(), 0
        for rel, line, n in vault.redacted(snapdir):
            key = vault.entry_id(rel, line, n)
            if key in seen: continue
            seen.add(key)
            if key in vals and not a.all: continue
            asked += 1
            v = getpass.getpass(f"  {rel}\n    {show(line, n)}\n    value{' (stored: Enter keeps it)' if key in vals else ''}: ")
            if v == "-": vals.pop(key, None)
            elif v: vals[key] = v
        stale = [k for k in vals if k not in seen]
        for k in stale: vals.pop(k)                     # the line changed or is gone: its old value no longer applies
        if stale: print(f"  {len(stale)} stored value(s) no longer in the snapshot: removed")
        for c in vault.logins_needed(snapdir):
            if c in logins and not a.all: continue
            asked += 1
            print(f"  SMB login for the mounts that use {c}:")
            u = input(f"    username{' [' + logins[c]['username'] + ']' if c in logins else ''} (Enter = skip): ").strip() or logins.get(c, {}).get("username", "")
            if not u: continue
            p = getpass.getpass("    password (hidden): ") or logins.get(c, {}).get("password", "")
            dom = input(f"    domain/workgroup (Enter = {logins.get(c, {}).get('domain') or 'none'}): ").strip() or logins.get(c, {}).get("domain", "")
            logins[c] = {"username": u, "password": p, "domain": dom}
        for u in vault.samba_users(snapdir):
            if u in samba and not a.all: continue
            asked += 1
            p1 = getpass.getpass(f"  Samba password for {u} (Enter = skip, set it during the rebuild): ")
            if p1 and p1 == getpass.getpass("    again: "): samba[u] = p1
            elif p1: print("    didn't match: skipped")
        vault.save(data, pw)
        total = len(seen) + len(vault.logins_needed(snapdir)) + len(vault.samba_users(snapdir))
        have = len(vals) + len([c for c in vault.logins_needed(snapdir) if c in logins]) + len([u for u in vault.samba_users(snapdir) if u in samba])
        print(f"  {G}✓{N} {name}: {have} of {total} stored" + ("" if asked else " (nothing new to ask)"))
    print(f"\nSaved in {vault.DEFAULT} (encrypted). recover.py uses it automatically.")

def cmd_status(_a):
    cfg, devs = load_conf()
    data = vault.load(vault.DEFAULT)[0] if os.path.exists(vault.DEFAULT) else None
    if data is None: print(f"no secrets vault yet ({vault.DEFAULT}): everything below is missing")
    data = data or json_empty()
    for name, d in devs.items():
        snapdir = os.path.join(cfg["snapshots"], name)
        if not os.path.isdir(snapdir): print(f"{Y}!{N} {name}: no snapshot yet"); continue
        vals, logins, samba = data["values"].get(name, {}), data["logins"].get(name, {}), data["samba"].get(name, {})
        miss = []
        for rel, line, n in vault.redacted(snapdir):
            if vault.entry_id(rel, line, n) not in vals: miss.append(f"{rel}: {show(line, n)}")
        miss += [f"SMB login {c}" for c in vault.logins_needed(snapdir) if c not in logins]
        miss += [f"Samba password for {u}" for u in vault.samba_users(snapdir) if u not in samba]
        miss = list(dict.fromkeys(miss))
        print(f"{G}✓{N} {name}: nothing missing" if not miss else f"{Y}!{N} {name}: {len(miss)} missing")
        for m in miss[:40]: print(f"    {m}")
        if len(miss) > 40: print(f"    … and {len(miss) - 40} more")

def json_empty():
    import json
    return json.loads(json.dumps(vault.EMPTY))

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("config", help="create or update devices.conf")
    s = sub.add_parser("secrets", help="fill in blanked values, SMB logins and Samba passwords")
    s.add_argument("devices", nargs="*"); s.add_argument("--all", action="store_true", help="ask again for stored values too")
    sub.add_parser("status", help="what's still missing per server")
    sub.add_parser("archive", help="secrets archive: your passphrase, primary + alternate locations, which files (secrets_archive.py setup)")
    a = ap.parse_args()
    if a.cmd != "status" and not sys.stdin.isatty():
        sys.exit("setup.py asks questions, so run it in a terminal (an SSH session is fine), not from a script, cron or a pipe.\n"
                 "For a non-interactive look at what's missing: python3 setup.py status")
    if not shutil.which("gpg") and a.cmd in (None, "secrets", "status"): sys.exit("gpg isn't installed: sudo apt install gnupg")
    if a.cmd == "config": return cmd_config(a)
    if a.cmd == "secrets": return cmd_secrets(a)
    if a.cmd == "status": return cmd_status(a)
    if a.cmd == "archive": return archive_setup()
    if not os.path.exists(CONF): cmd_config(a)
    cfg, devs = load_conf()
    missing = [n for n in devs if not os.path.isdir(os.path.join(cfg["snapshots"], n))]
    if missing:
        if yesno(f"No snapshot yet for {', '.join(missing)}. Take them now?"):
            subprocess.run([sys.executable, os.path.join(HERE, "snapshot.py"), *missing])
    a.devices, a.all = [], False
    cmd_secrets(a)
    import secrets_archive as sa
    if not sa.load_archive_conf(CONF)["locations"] and yesno("Set up the secrets archive too (the real secret files, kept in a primary + alternate places)?"):
        archive_setup()

def archive_setup():
    import secrets_archive as sa
    sa.cmd_setup(argparse.Namespace(config=CONF))

if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nstopped: nothing more was saved (answers already confirmed are kept)")
