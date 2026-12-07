"""devices.py – reads devices.conf (shared by snapshot.py, recover.py and healthcheck.py)."""
import configparser, os, sys

HERE = os.path.dirname(os.path.realpath(__file__))
DEFAULTS = {"snapshots": "~/server-snapshots", "git_push": "no", "ssh": "", "home_paths": "", "compose_dir": "",
            "appdata_dir": "", "appdata_backups": "", "link_speed": "", "ping": "", "order": "50"}

def load(path=None):
    """Returns (settings, {device: settings}). Device sections inherit [defaults]."""
    path = os.path.expanduser(path or os.path.join(HERE, "devices.conf"))
    if not os.path.exists(path):
        sys.exit(f"no config at {path}: copy devices.conf.example to devices.conf and fill it in")
    cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"), interpolation=None)
    cp.read(path)
    base = {**DEFAULTS, **(dict(cp["defaults"]) if cp.has_section("defaults") else {})}
    cfg = {"_path": path, "snapshots": os.path.expanduser(base["snapshots"]), "git_push": base["git_push"].lower() in ("yes", "true", "1")}
    devs = {}
    for s in cp.sections():
        if s in ("defaults", "archive"): continue          # [archive] = secrets_archive.py settings
        d = {**base, **dict(cp[s])}
        d.pop("snapshots", None); d.pop("git_push", None)
        d["link_speed"] = int(d["link_speed"]) if str(d["link_speed"]).strip().isdigit() else None
        d["ping"] = [p for p in d["ping"].replace(",", " ").split() if p]
        d["order"] = int(d["order"]) if str(d["order"]).isdigit() else 50
        devs[s] = d
    devs = dict(sorted(devs.items(), key=lambda kv: kv[1]["order"]))
    return cfg, devs
