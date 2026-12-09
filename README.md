# srs-status

Network status page for Siebert Services, hosted on Cloudflare Pages
(srs-status.pages.dev).

- `agent-status.sh` - the LAN agent. Put it on any always-on box (Synology,
  Proxmox host, etc.), run it from cron every minute. It pings your gear and
  reports to the status site.
- `index.html` - the status page front end.
- `functions/` - the Pages Functions (API endpoints). Not needed on the LAN
  box; they run on Cloudflare.

Setup: see the one-line installer in the agent email, then add a cron entry
(`* * * * * /volume1/scripts/agent-status.sh`) or a Synology Task Scheduler
job running every minute as root.
