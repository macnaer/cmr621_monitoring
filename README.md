# CMR621 Network Monitoring

Docker-based implementation for the CMR621 network monitoring system. The
configuration is maintained in this repository; a Jenkins pipeline deploys
the `main` branch to the monitoring VM.

## Stack

- Host: Ubuntu Server 26.04 VM with Docker Compose.
- Runtime: OMD Labs 5.70 container, configured to use Naemon and Thruk.
- Configuration source of truth: this Git repository.
- CI: a Jenkins pipeline on the remote-docker agent deploys the main branch
  to the monitoring VM.
- Notifications: monitoring alerts go to Telegram as Naemon notifications
  (WARNING, CRITICAL, UNKNOWN and the recoveries for services; DOWN,
  UNREACHABLE and UP for hosts), re-notified once an hour while non-OK. The
  Jenkins pipeline separately reports its own build results to Telegram.
- Grafana and centralized syslog are out of scope for the current deployment.

The OMD image bundles optional tools, but this project exposes only its HTTPS
web endpoint and configures Naemon with Thruk as the default UI. OMD Labs
5.70 does not include Nagios Core; Naemon is the supported Nagios-compatible
core in this image. The container is Debian-based; the VM host remains
Ubuntu Server 26.04.

## Monitored devices

The inventory is in `bootstrap/inventory/devices.yml` and mirrors the IPAM
at `http://10.7.99.101:8000/api/ip-addresses/`. The IPAM holds the network
devices; the workstations it lists with the tag `pc` are not monitored and
are not part of the inventory.

- 1 Cisco router, `rtr1.academy`, monitored at `10.7.0.101`.
- 2 Cisco switches, `sw3.school` and `sw3.academy`.
- 3 MikroTik routers, `gw1.academy` and the WiFi controllers `wifi.academy`
  and `wifi.school`.
- 7 MikroTik WiFi access points, the `cap.*` hosts.
- 10 Hikvision IP cameras.

Every network device with an address is enabled, an unreachable device shows
up as DOWN in Thruk instead of PENDING. The cameras stay disabled, the IPAM
has no addresses for them. A device that is added later stays disabled until
its reachability from the monitoring VM has been confirmed.

Every device with an address becomes a host object, so that it is a member
of its host groups. The devices that are not enabled are known to the core
but are not checked, and the devices without an address are not rendered at
all. The field semantics and the rendering rules are in
[docs/inventory.md](docs/inventory.md).

## Host groups

The Naemon host groups are defined in `bootstrap/nagios/hostgroups.cfg`.
Every device in the inventory lists the groups it belongs to.

| Host group | Members | Rule |
| --- | --- | --- |
| `network_devices` | 13 | every network device |
| `cisco_routers` | 1 | the IPAM tags `cisco` and `router` |
| `cisco_switches` | 2 | the IPAM tags `cisco` and `switch` |
| `mikrotik_routers` | 3 | the IPAM tags `mikrotik` and `router` |
| `mikrotik_wifi_caps` | 9 | the IPAM tags `mikrotik` and `WI-FI` |
| `ip_cameras` | 0 | the IPAM tags `camera` or `hikvision` |

`ip_cameras` stays empty because the IPAM holds no camera entries. A host
group without a member is invisible in the web interface, and the group
authorization is strict; both rules and the contact that makes the groups
visible are explained in [docs/troubleshooting.md](docs/troubleshooting.md).

## IPAM synchronisation

`bootstrap/scripts/sync_ipam.py` compares the inventory with the IPAM and
prints the differences; `--emit` prints the YAML fragment for the devices
that are missing from the inventory. After a change in the IPAM, run the
script, update the inventory and open a pull request.

```sh
python bootstrap/scripts/sync_ipam.py
```

The inventory stays the source of truth for the monitoring configuration;
the IPAM only provides the device list.

## Quick start

Create the local secret files before starting Compose. Never commit them:

- `secrets/omd_admin_password` — password for the OMD/Thruk administrator.
- `secrets/snmp_community` — the read-only SNMPv2c community configured on
  the network devices.
- `secrets/.env` (optional) — the Telegram bot token (`TELEGRAM_TOKEN_CMR621`)
  and chat id (`TELEGRAM_CHAT_ID_CMR621`) for the monitoring alerts; the
  Jenkins pipeline writes it during deployment, and when it is absent the
  alerts are disabled.

Each file contains only the exact value, on one line, without quotes or a
prefix. Generate the administrator password on the Docker VM:

```sh
mkdir -p secrets
openssl rand -base64 36 | tr -d '\n' > secrets/omd_admin_password
chmod 600 secrets/omd_admin_password
```

The HTTPS port is bound to the Docker server management address
`10.7.99.103` on port `8443`. Restrict access to this port with the VM
firewall so only the administration network can reach it.

From the repository root:

1. Create the secret files described above.
2. Run `docker compose build` once to add `htpasswd` (from
   `apache2-utils`) to the image.
3. Run `docker compose up -d`.
4. Open `https://10.7.99.103:8443/demo/`, user `omdadmin`, the password from
   the secret file.

The image uses a self-signed TLS certificate by default, so the browser will
show a certificate warning until a trusted certificate or a reverse proxy is
configured. The named Docker volume `omd-sites` persists the OMD site.

No credentials are committed. The private management IP for `rtr1.academy`
is intentionally recorded in the inventory; the SNMP secrets remain in
ignored local files.

## Documentation

| Document | Content |
| --- | --- |
| [docs/runbook.md](docs/runbook.md) | deploy, rollback, rotation, lockout recovery, verifying the deployed state |
| [docs/ci-cd.md](docs/ci-cd.md) | the Jenkins pipeline, its stages, the branch policy, the scratch validation, the secrets during a run |
| [docs/checks.md](docs/checks.md) | the deployed checks, their commands and thresholds |
| [docs/inventory.md](docs/inventory.md) | the inventory schema, the rendering rules, the validations |
| [docs/planned-checks.md](docs/planned-checks.md) | the checks that are planned but not implemented, per device class |
| [docs/troubleshooting.md](docs/troubleshooting.md) | the known failure modes, their causes and the diagnostics |
| [docs/runbooks/](docs/runbooks/) | the HTML alert runbooks, one per alert, in the shared T2 theme |

The agent skills of this repository live in `.opencode/skills/`:
`cmr621-deploy` for deployments and recoveries, `cmr621-troubleshoot` for
diagnosing the running core, `cmr621-checks` for adding and modifying
checks, `cmr621-ipam-sync` for the IPAM synchronisation and
`cmr621-runbooks` for the alert runbooks. OpenCode discovers them
automatically, and they are listed with their activation conditions in
`AGENTS.md`. The prompt templates in `.opencode/commands/` expose the two
most frequent tasks as `/runbook` and `/verify-deploy`.

## Current implementation boundary

This bootstrap does not include Grafana, syslog, or long-term metrics
storage. Telegram is used for the monitoring alerts (the Naemon
notifications described in `docs/checks.md`) and, separately, for the
Jenkins build notifications. Every network device with an address is
enabled, the cameras remain disabled until they have an address.
Temperature and hardware checks are enabled only after confirming that the
devices expose the required sensors.
