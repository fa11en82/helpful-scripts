# healthcheck.py: is everything running as well as it should?

[← server-rebuild](../README.md)

```
python3 healthcheck.py                   # this server
python3 healthcheck.py --all             # every server in devices.conf
python3 healthcheck.py --all --quiet     # only what needs attention
python3 healthcheck.py --speed 1000 --ping 192.0.2.10   # without a devices.conf
python3 healthcheck.py --all --json      # one JSON line per server, for your own reports
```

It checks without changing anything or needing sudo.

**Network**
- link speed against `link_speed` (a slow link usually means a bad cable or a 10/100 switch port: it tells you which)
- link drops, cable errors, receive-buffer overflows
- NIC hangs and NFS/SMB timeouts in the kernel log
- ping loss and latency to the router, your `ping` hosts and the internet
- DNS
- every network mount: mounted, readable within 5 s, NFS mounted `hard`, SMB 3.x
- your `/etc/sysctl.d` settings are active

**System**
- clock in sync
- failed services
- stopped, unhealthy or crash-looping containers
- disks filling up
- a restart waiting, or a newer kernel installed than the one running

`✗`/`!` are problems (exit code 1). `→` are suggestions for running better, each with the command that fixes it.
[recover.py](recover.md) runs it as its last step.

## Weekly report

Run it from cron after a scheduled restart, and mail (or post) the result:
```
40 2 * * 5 cd ~/helpful-scripts/server-rebuild && python3 healthcheck.py --all --quiet > health.txt || mail -s "health" you@example.com < health.txt
```
