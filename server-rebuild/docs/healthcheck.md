# healthcheck.py: manual

[← server-rebuild](../README.md)

Checks whether a server's network and system are running as well as they should. For anything that could run better,
it suggests a fix with the exact command. It changes nothing and needs no sudo.

- [What you need](#what-you-need)
- [Use](#use)
- [What it checks](#what-it-checks)
- [Reading the output](#reading-the-output)
- [Weekly report](#weekly-report)
- [Troubleshooting](#troubleshooting)

## What you need

- Python 3.
- For `--all`: a `devices.conf` and SSH key login to each server.
- Optional, in `devices.conf`: `link_speed` (the expected Mb/s) and `ping` (your NAS or other servers).
- Without a config, pass the same values with `--speed` and `--ping`.

## Use

```
python3 healthcheck.py                   # this server
python3 healthcheck.py --all             # every server in devices.conf
python3 healthcheck.py --all --quiet     # only what needs attention
python3 healthcheck.py --speed 1000 --ping 192.0.2.10   # without a devices.conf
python3 healthcheck.py --all --json      # one JSON line per server, for your own reports
```

| Option | What it does |
|---|---|
| `--all` | Check every server in `devices.conf` over ssh |
| `--quiet` | Print only problems and suggestions |
| `--json` | One JSON line per server: host, boot time, problems, suggestions |
| `--speed MBPS` | Expected link speed (overrides `link_speed`) |
| `--ping HOST` | An extra host to ping; repeat it for more |
| `--config FILE` | Another `devices.conf` |

[recover.py](recover.md) runs it as its last step.

## What it checks

**Network**
- Link speed against `link_speed`. A slow link usually means a bad cable or a 10/100 switch port, and it tells you which.
- Link drops, cable errors and receive-buffer overflows.
- NIC hangs, and NFS or SMB timeouts in the kernel log.
- Ping loss and latency to the router, your `ping` hosts and the internet.
- DNS.
- Every network mount: that it's mounted and readable within 5 s, that NFS is mounted `hard`, and that SMB is 3.x.
- That your `/etc/sysctl.d` settings are active.

**System**
- The clock is in sync.
- Failed services.
- Stopped, unhealthy or crash-looping containers.
- Disks filling up.
- A restart waiting, or a newer kernel installed than the one running.

## Reading the output

| Mark | Meaning |
|---|---|
| `✓` | fine |
| `✗` / `!` | a problem; the exit code will be 1 |
| `→` | a suggestion for running better, with the command that does it |

The exit code is 0 when there are no problems. Suggestions on their own don't change it.

## Weekly report

Run it from cron after a scheduled restart, and mail (or post) the result:
```
crontab -e
40 2 * * 5 cd ~/helpful-scripts/server-rebuild && python3 healthcheck.py --all --quiet > health.txt || mail -s "health" you@example.com < health.txt
```
Or use `--json` and send each line to a chat webhook with your own script.

## Troubleshooting

| Problem | Fix |
|---|---|
| A slow link is flagged that you can't fix (an old switch) | Set that server's `link_speed` to the real speed (e.g. `100`) in `devices.conf` |
| A `ping` host shows loss only at night | Backups saturating the link; compare with your backup times |
| `ring was full N times` | Raise the NIC receive ring; the suggestion shows the `ethtool -G` command and how to make it permanent |
| `--all`: a server times out | It's down, or needs `ssh-copy-id` |
