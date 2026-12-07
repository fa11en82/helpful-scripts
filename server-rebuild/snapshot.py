#!/usr/bin/env python3
"""snapshot.py – take a snapshot of one, several or all servers in devices.conf, into <snapshots>/<device>/.

    python3 snapshot.py                       # every device in devices.conf
    python3 snapshot.py web1 nas-client       # only these
    python3 snapshot.py --config other.conf   # a different config (default: devices.conf next to this script)

For each device it runs collect.py there (over ssh, or locally if it's this machine), with that device's home_paths
and compose_dir, and replaces <snapshots>/<device>/ with the result. Secrets are blanked on the server before they
leave it. If the snapshots folder is a git repo it commits (and pushes, with git_push = yes): run it from cron
nightly and you get a history of every change. Exit code 1 if any device failed.
"""
import argparse, io, os, shutil, socket, subprocess, sys, tarfile, time
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from devices import load

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("devices", nargs="*", help="device names (default: all in the config)")
    ap.add_argument("--config", help="path to devices.conf")
    a = ap.parse_args()
    cfg, devs = load(a.config)
    names = a.devices or list(devs)
    unknown = [n for n in names if n not in devs]
    if unknown: sys.exit(f"not in {cfg['_path']}: {', '.join(unknown)} (known: {', '.join(devs)})")
    out = cfg["snapshots"]; os.makedirs(out, exist_ok=True)
    src = open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "collect.py")).read()
    me, failed, done = socket.gethostname(), [], []
    for n in names:
        d = devs[n]
        args = ["--home", d["home_paths"], "--compose", d["compose_dir"]]
        local = d["ssh"] in ("", "local", me, "localhost")
        cmd = [sys.executable, "-", *args] if local else \
              ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", d["ssh"], "python3", "-", *(f"'{x}'" for x in args)]
        try:
            r = subprocess.run(cmd, input=src.encode(), capture_output=True, timeout=600)
            if r.returncode != 0 or len(r.stdout) < 100: raise RuntimeError(r.stderr.decode(errors="replace").strip()[-300:] or f"exit {r.returncode}")
            dest = os.path.join(out, n)
            tmp = dest + ".new"; shutil.rmtree(tmp, ignore_errors=True)
            with tarfile.open(fileobj=io.BytesIO(r.stdout), mode="r:gz") as t: t.extractall(tmp, filter="data")
            shutil.rmtree(dest, ignore_errors=True); os.rename(tmp, dest)
            files = sum(len(f) for _, _, f in os.walk(dest))
            print(f"✓ {n}: {files} files"); done.append(f"{n} ({files} files)")
        except Exception as e:
            print(f"✗ {n}: {e}"); failed.append(n)
    if os.path.isdir(os.path.join(out, ".git")):
        g = lambda *x: subprocess.run(["git", "-C", out, *x], capture_output=True, text=True)
        g("add", "-A")
        if g("diff", "--cached", "--quiet").returncode != 0:
            stat = g("diff", "--cached", "--shortstat").stdout.strip()
            g("commit", "-qm", f"Snapshot {time.strftime('%F %H:%M')}: {stat}\n\n" + "\n".join(done))
            print(f"committed: {stat}")
            if cfg["git_push"]:
                p = g("push", "-q"); print("pushed" if p.returncode == 0 else f"✗ push failed: {p.stderr.strip()[-200:]}")
                if p.returncode != 0: failed.append("git push")
        else: print("no changes")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
