#!/usr/bin/env python3
"""healthcheck.py – is this server running as well as it should? Checks only, changes nothing, no sudo.

    python3 healthcheck.py                       # this server
    python3 healthcheck.py --all                 # every device in devices.conf, over ssh
    python3 healthcheck.py --quiet               # only problems and suggestions
    python3 healthcheck.py --json                # one JSON line per server (for your own reports/alerts)
    python3 healthcheck.py --speed 1000 --ping 192.0.2.10   # without a devices.conf

Network: link speed/duplex (against link_speed in devices.conf), link drops since boot, cable/port error counters,
receive-ring overflows, kernel log (NIC hangs, NFS "not responding", SMB reconnects, stale handles), ping loss and
latency to the router, your ping hosts and the internet, DNS, every network mount in /etc/fstab (mounted, readable
within 5 s, NFS mounted hard, SMB 3.x), TCP tuning in /etc/sysctl.d/*.conf against the running values.
System: clock synced, failed services, containers not running/unhealthy, disks filling up, a restart waiting, kernel.
Problems fail the check (exit 1); suggestions ("could run better", each with its fix) don't.
recover.py runs it as its last step. Needs only Python 3 and the usual Ubuntu tools (ip, ping, ethtool, journalctl).
"""
import argparse, glob, io, json, os, re, socket, subprocess, sys, time

SPEED = None        # expected link speed in Mb/s (--speed or link_speed in devices.conf); None = don't check
PING = []           # extra hosts to ping (--ping or ping in devices.conf)
MAX_AVG_MS = {"lan": 1.5, "lan-100": 5.0, "internet": 80.0}
G, Y, RD, N = ("\033[32m", "\033[33m", "\033[31m", "\033[0m") if sys.stdout.isatty() else ("", "", "", "")
PROBLEMS = []      # wrong: fails the check
SUGGEST = []       # works, but could run better: printed with a suggestion, doesn't fail
QUIET = False
BOOT = time.time() - float(open("/proc/uptime").read().split()[0])

def ok(m):
    if not QUIET: print(f"  {G}✓{N} {m}")
def bad(m): print(f"  {RD}✗{N} {m}"); PROBLEMS.append(m)
def warn(m): print(f"  {Y}!{N} {m}"); PROBLEMS.append(m)
def suggest(m): print(f"  {Y}→{N} suggestion: {m}"); SUGGEST.append(m)
def sh(cmd, timeout=30):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (subprocess.TimeoutExpired, FileNotFoundError): return ""
def sysfs(dev, f):
    try: return open(f"/sys/class/net/{dev}/{f}").read().strip()
    except OSError: return ""

def default_route():
    m = re.search(r"default via (\S+) dev (\S+)", sh(["ip", "route", "show", "default"]))
    return (m.group(1), m.group(2)) if m else (None, None)

def check_link(host, dev):
    speed, duplex = sysfs(dev, "speed"), sysfs(dev, "duplex")
    want = SPEED
    s = f"{dev}: {speed} Mb/s {duplex}"
    if not speed or speed == "-1": bad(f"{dev}: no link")
    elif want and int(speed) < want:
        partner = re.search(r"Link partner advertised link modes:\s*(.*?)\n\s*Link partner advertised pause", sh(["ethtool", dev]), re.S)
        modes = " ".join(partner.group(1).split()) if partner else "?"
        hint = "the switch/router port offers no gigabit: other port or cable" if partner and "1000" not in modes else "reseat/replace the cable, check the switch port"
        bad(f"{s}, expected {want} (link partner offers: {modes}): {hint}")
    elif duplex != "full": bad(f"{s}: half duplex (cable or switch port)")
    elif want and int(speed) > want: warn(f"{s}: faster than expected {want}: update link_speed in devices.conf")
    else: ok(s + (f" (expected {want})" if want else ""))
    cc = int(sysfs(dev, "carrier_changes") or 0)          # a normal boot gives 2 (down at init, up)
    if cc > 4: warn(f"{dev}: link went down {(cc - 2) // 2} time(s) since boot (carrier_changes {cc}): `journalctl -k | grep {dev}`")
    stats = {}
    for l in sh(["ethtool", "-S", dev]).splitlines():
        m = re.match(r"\s*(\w+):\s*(\d+)$", l)
        if m: stats[m.group(1)] = int(m.group(2))
    # physical errors (cable/port): CRC, alignment, length. Missed / no_buffer = the receive ring was full (tuning, below).
    phys = {k: v for k, v in stats.items() if v and re.search(r"crc|align|length_err|symbol|carrier", k)}
    rx = stats.get("rx_packets") or int(sysfs(dev, "statistics/rx_packets") or 1)
    missed = stats.get("rx_missed_errors", 0)
    if phys and sum(phys.values()) > max(100, rx // 1000000):
        warn(f"{dev}: cable/port errors since boot {phys}: reseat or replace the cable, try another switch port")
    elif missed > rx // 1000:
        warn(f"{dev}: dropped {missed} of {rx} received packets (>0.1%): receive ring too small or CPU too busy")
    elif stats: ok(f"{dev}: no cable/port errors" + (f", {missed} of {rx} packets missed ({100 * missed / rx:.4f}%)" if missed else ", no packets missed"))
    # optimization hints
    ring = sh(["ethtool", "-g", dev])
    mx = re.search(r"maximums:.*?RX:\s*(\d+)", ring, re.S); cur = re.search(r"Current hardware settings:.*?RX:\s*(\d+)", ring, re.S)
    drops = stats.get("rx_missed_errors", 0) + stats.get("rx_no_buffer_count", 0)
    if mx and cur and drops > 0 and int(cur.group(1)) < int(mx.group(1)):
        suggest(f"{dev}'s receive ring was full {drops:,} times since boot ({cur.group(1)} slots of max {mx.group(1)}): "
                f"`sudo ethtool -G {dev} rx {mx.group(1)}` (make it permanent with a udev rule or networkd-dispatcher)")
    eee = sh(["ethtool", "--show-eee", dev])
    if cc > 4 and re.search(r"EEE status: enabled - active", eee):
        suggest(f"{dev} has Energy-Efficient Ethernet on and its link dropped since boot: try `sudo ethtool --set-eee {dev} eee off`")

def check_kernel_log(dev):
    log = sh(["journalctl", "-k", "-b", "--no-pager", "-q"], 60)
    if not log:
        if not QUIET: print("  · kernel log not readable without sudo here (add your user to group adm: sudo usermod -aG adm $USER): skipped")
        return
    pats = {"NIC hang": r"Hardware Unit Hang|tx timeout|NETDEV WATCHDOG", "link down": rf"{dev}: (NIC )?Link is Down",
            "NFS not responding": r"nfs: server \S+ not responding", "SMB reconnect": r"CIFS.*(reconnect|has not responded)",
            "stale file handle": r"[Ss]tale file handle"}
    hits = {k: len(re.findall(p, log)) for k, p in pats.items()}
    hits = {k: v for k, v in hits.items() if v}
    if hits: warn("kernel log since boot: " + ", ".join(f"{v}× {k}" for k, v in hits.items()))
    else: ok("kernel log since boot: no NIC hangs, link drops, NFS timeouts or SMB reconnects")

def ping(name, ip, limit):
    o = sh(["ping", "-q", "-n", "-c", "20", "-i", "0.2", "-W", "1", ip], 30)
    loss = re.search(r"([\d.]+)% packet loss", o)
    rtt = re.search(r"= [\d.]+/([\d.]+)/([\d.]+)/", o)
    if not loss: bad(f"ping {name} ({ip}): no answer"); return
    l, avg, mx = float(loss.group(1)), float(rtt.group(1)) if rtt else 0, float(rtt.group(2)) if rtt else 0
    s = f"ping {name}: {l:g}% loss, avg {avg:.2f} ms, max {mx:.1f} ms"
    if l > 0: bad(s)
    elif avg > limit: warn(f"{s} (want avg < {limit} ms)")
    else: ok(s)

def check_dns():
    for n in ("github.com", "ubuntu.com"):
        try: socket.getaddrinfo(n, 443); ok(f"DNS resolves {n}")
        except OSError as e: bad(f"DNS can't resolve {n}: {e}")

def check_mounts():
    want = []
    for l in open("/etc/fstab"):
        f = l.split()
        if len(f) >= 4 and not l.lstrip().startswith("#") and f[2] in ("nfs", "nfs4", "cifs", "smb3") and "noauto" not in f[3].split(","):
            want.append((f[1], f[2]))
    if not want: ok("no network mounts in /etc/fstab"); return
    live = {}
    for l in open("/proc/mounts"):
        f = l.split()
        live[f[1].replace("\\040", " ")] = (f[2], f[3].split(","))
    good, issues = 0, []
    for mp, typ in want:
        mp = mp.replace("\\040", " ")
        if mp not in live: issues.append(f"{mp} not mounted (sudo mount {mp})"); continue
        ftype, opts = live[mp]
        try:
            r = subprocess.run(["timeout", "5", "ls", "-f", mp], capture_output=True, text=True)
            if r.returncode != 0: issues.append(f"{mp} not readable ({(r.stderr.strip() or 'timed out')[:60]})"); continue
        except OSError: pass
        if ftype.startswith("nfs"):
            if "hard" not in opts: issues.append(f"{mp}: NFS mounted soft (want hard: a soft mount returns I/O errors during a blip)")
            v = next((o for o in opts if o.startswith("vers=")), "")
            if v and v in ("vers=2", "vers=3") : suggest(f"{mp}: NFS {v}: if the server supports it, vers=4.1 is faster and more robust")
        if ftype in ("cifs", "smb3"):
            v = next((o for o in opts if o.startswith("vers=")), "")
            if v and not v.startswith("vers=3"): issues.append(f"{mp}: SMB {v} (old, slow and insecure: use vers=3.1.1)")
        good += 1
    for i in issues: bad(i)
    if good: ok(f"{good} of {len(want)} network mounts mounted, readable, with the right options")

def check_tcp():
    """Every setting in your own /etc/sysctl.d/*.conf (not the packaged 10-/50-/99- defaults) must be the running value."""
    diff, n = [], 0
    for conf in sorted(glob.glob("/etc/sysctl.d/*.conf")):
        if os.path.islink(conf) or re.match(r"(10|50|99)-", os.path.basename(conf)): continue
        for l in open(conf, errors="replace"):
            if "=" not in l or l.lstrip().startswith(("#", ";")): continue
            k, v = (x.strip() for x in l.split("=", 1)); n += 1
            cur = " ".join(sh(["sysctl", "-n", k.lstrip("-")]).split())
            if cur and cur != " ".join(v.split()): diff.append(f"{k} = {cur} (want {v}, {os.path.basename(conf)})")
    if diff: bad("kernel settings not active: " + "; ".join(diff) + " → sudo sysctl --system")
    elif n: ok(f"{n} kernel setting(s) from /etc/sysctl.d active")

def check_system(host):
    if sh(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]).strip() == "yes": ok("clock synced (NTP)")
    else: warn("clock not synced: `timedatectl timesync-status` (wrong time breaks TLS and log times)")
    if os.path.exists("/var/run/reboot-required"):
        suggest("updates are waiting for a restart (/var/run/reboot-required): restart at a quiet time")
    run_k = os.uname().release
    kernels = sorted(glob.glob("/boot/vmlinuz-*-generic"), key=lambda f: [int(x) if x.isdigit() else 0 for x in re.split(r"[.-]", f[14:])])
    if kernels and kernels[-1][14:] != run_k and not os.path.exists("/var/run/reboot-required"):
        suggest(f"running kernel {run_k}, newest installed {kernels[-1][14:]}: restart to use it")
    failed = [l.split()[1] if l.split()[0] in "●*" else l.split()[0] for l in sh(["systemctl", "--failed", "--no-legend", "--plain"]).splitlines() if l.strip()]
    if failed: bad(f"failed services: {', '.join(failed)} (`systemctl status <name>`, `journalctl -u <name> -b`)")
    else: ok("no failed services")
    d = sh(["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}"])
    if d:
        lines = [l.split("\t", 1) for l in d.splitlines() if "\t" in l]
        sick = [f"{n} ({st})" for n, st in lines if not st.startswith("Up") or "unhealthy" in st or "Restarting" in st]
        if sick: bad(f"containers not healthy: {', '.join(sick)} (`docker logs <name>`)")
        else: ok(f"{len(lines)} containers up" + (f", {sum('(healthy)' in st for _, st in lines)} healthy" if any('(healthy)' in st for _, st in lines) else ""))
        rs = [n for n, st in lines if re.search(r"Up (\d+ seconds|About a minute|[1-9] minutes)", st)]
        up_min = (time.time() - BOOT) / 60
        if rs and up_min > 30: suggest(f"container(s) restarted in the last 10 min, long after boot: {', '.join(rs)} (crash loop? `docker inspect -f '{{{{.RestartCount}}}}' <name>`)")
    full, high = [], []
    for l in sh(["df", "-P", "-x", "tmpfs", "-x", "devtmpfs", "-x", "overlay", "-x", "squashfs", "-x", "nfs4", "-x", "nfs", "-x", "cifs", "-x", "efivarfs"]).splitlines()[1:]:
        f = l.split()
        if len(f) < 6 or int(f[1]) < 1000000: continue
        pct = int(f[4].rstrip("%"))
        if pct >= 95: full.append(f"{f[5]} {pct}%")
        elif pct >= 85: high.append(f"{f[5]} {pct}%")
    if full: bad(f"disk almost full: {', '.join(full)}")
    if high: suggest(f"disk filling up: {', '.join(high)} (`docker image prune -a --filter until=168h`, old logs, `du -xh -d1 <path> | sort -h`)")
    if not full and not high: ok("local disks below 85 %")

def main_local(host):
    gw, dev = default_route()
    print(f"== {host}")
    if not dev: bad("no default route"); return
    check_link(host, dev)
    check_kernel_log(dev)
    slow = (SPEED or 1000) < 1000
    ping("router", gw, MAX_AVG_MS["lan-100" if slow else "lan"])
    for ip in PING:
        if ip not in (host, gw): ping(ip, ip, MAX_AVG_MS["lan-100" if slow else "lan"])
    ping("internet (1.1.1.1)", "1.1.1.1", MAX_AVG_MS["internet"])
    check_dns()
    check_mounts()
    check_tcp()
    check_system(host)

def run_all(devs, flags):
    """Run this script on every device (locally if it's this machine, otherwise over ssh)."""
    me, src = socket.gethostname(), open(os.path.realpath(__file__)).read()
    for name, d in devs.items():
        f = list(flags) + (["--speed", str(d["link_speed"])] if d["link_speed"] else []) + sum((["--ping", p] for p in d["ping"]), [])
        local = d["ssh"] in ("", "local", "localhost", me) or name == me
        cmd = [sys.executable, "-", *f] if local else \
              ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR", d["ssh"], "python3", "-", *f]
        try: r = subprocess.run(cmd, input=src, text=True, capture_output=True, timeout=300); yield name, r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired: yield name, 255, "", "timed out after 5 min"

def main():
    global QUIET, SPEED, PING
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--all", action="store_true", help="check every device in devices.conf over ssh")
    ap.add_argument("--config", help="devices.conf (default: next to this script)")
    ap.add_argument("--speed", type=int, help="expected link speed in Mb/s")
    ap.add_argument("--ping", action="append", default=[], help="extra host to ping (repeat for more)")
    ap.add_argument("--quiet", action="store_true", help="print only problems and suggestions")
    ap.add_argument("--json", action="store_true", help="print one JSON line: host, boot time, problems, suggestions")
    a = ap.parse_args()
    QUIET = a.quiet or a.json
    host = socket.gethostname()
    conf = a.config or os.path.join(os.path.dirname(os.path.realpath(__file__)), "devices.conf")
    devs = {}
    if os.path.exists(os.path.expanduser(conf)) and "<stdin>" not in __file__:
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
        from devices import load
        devs = load(conf)[1]
    if a.all:
        if not devs: sys.exit("--all needs a devices.conf (copy devices.conf.example)")
        code = 0
        for h, rc, o, e in run_all(devs, (["--quiet"] if a.quiet else []) + (["--json"] if a.json else [])):
            if a.json and not o.strip(): o = json.dumps({"host": h, "unreachable": e.strip()[:200]}) + "\n"
            sys.stdout.write(o or f"== {h}\n  {RD}✗{N} unreachable: {e.strip()[:120]}\n"); code |= rc != 0
        sys.exit(code)
    d = devs.get(host, {})
    SPEED = a.speed or d.get("link_speed")
    PING = a.ping or d.get("ping", [])
    if a.json:
        real, sys.stdout = sys.stdout, io.StringIO()
        try: main_local(host)
        except Exception as ex: PROBLEMS.append(f"health check crashed: {ex!r}")
        sys.stdout = real
        print(json.dumps({"host": host, "boot": time.strftime("%F %T", time.localtime(BOOT)), "kernel": os.uname().release,
                          "problems": PROBLEMS, "suggestions": SUGGEST}))
    else:
        main_local(host)
        if PROBLEMS or SUGGEST: print(f"  {len(PROBLEMS)} problem(s), {len(SUGGEST)} suggestion(s)")
        elif not QUIET: print("  all good")
    sys.exit(1 if PROBLEMS else 0)

if __name__ == "__main__":
    main()
