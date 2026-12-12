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
**The files.** Every deployment carries the Git revision into the container through `CMR621_REVISION` in the Compose environment. The playbook reads it and records it in the generated configuration:

```
# Generated from the Git inventory at revision 8f1c2d3e....
```

**The precached object configuration.** Naemon is started by OMD with the option `-u`, it reads the pre-processed object configuration from `var/naemon/objects.precache` instead of the object files in `etc/naemon/conf.d`. The playbook regenerates that file with `naemon -pv` after it has written the configuration, and the command also verifies it, so a broken configuration stops the container before the core starts. Without this step the core keeps the configuration of the previous deployment.

After the deployment the pipeline checks the configuration twice.

**The files.** `bootstrap/scripts/verify_applied_config.sh` compares the generated file in the container, it has to carry the revision of the build, and the copied files in the container, they have to be byte identical to the ones in the workspace.

**The running state.** The files in the site can be correct while the core runs something else, so the pipeline reads the state of the core from the Livestatus API and compares it with the repository. `bootstrap/scripts/check_applied_state.py` checks that

- every device of the inventory is known by the core,
- its host groups match the inventory,
- the active checks are enabled exactly for the enabled devices,
- the contact of the inventory is assigned to the host,
- every host group of the configuration is loaded by the core.

A host group without a member is reported as a note, it is invisible in the web interface until one of its devices is enabled.

Both checks fail the build when the configuration was not applied, and the rollback then restores the previous revision.

The revision of the running configuration can be read at any time:

```sh
docker compose -p cmr621_monitoring exec -T monitoring \
  head -1 /omd/sites/demo/etc/naemon/conf.d/cmr621-devices.cfg
```

### Rollback

The configuration is not part of the Docker image. `docker/Dockerfile` only adds `apache2-utils` to the upstream OMD image, so the image changes only when the Dockerfile changes. The configuration is mounted from the workspace into the container at `/root/ansible_dropin` and applied by the Ansible playbook when the container starts.

Restoring the image alone therefore leaves the new configuration in place. After every successful deployment the pipeline records the deployed revision in `/home/master/cmr621_monitoring/.deployed-revision`. When the verification fails, it restores the rollback image, checks the recorded revision out into the workspace, recreates the container and waits for the site. The configuration of the previous revision is live again, and the workspace is then restored to the new revision. The rollback passes the recorded revision into the container as well, so a configuration that carries the stamp shows the revision that is really running.

If the recorded revision is not in the workspace, for example after the agent was reinstalled, the pipeline cannot restore the configuration and prints the manual recovery command:

```sh
git -C /home/master/cmr621_monitoring checkout <revision>
docker compose -p cmr621_monitoring up -d --force-recreate
```

The waiting for the site lives in `bootstrap/scripts/wait_for_site.sh`. It is used by the deployment and by the rollback, because a running core also means that the startup playbook finished.

### Jenkins job configuration

- Job type: Pipeline, script from SCM.
- SCM: Git, `https://github.com/macnaer/cmr621_monitoring`, branch `main`.
- Trigger: poll the repository on a schedule, for example `*/5 * * * *`. The repository is public, so no credentials are needed.
- The job must be restricted to the `remote-docker` node. The agent user needs membership in the `docker` group and a Docker Compose v2 installation.
- The compose project name is pinned in `compose.yaml` (`name: cmr621_monitoring`) so the `omd-sites` volume keeps its name regardless of the working directory.

### Jenkins workspace

The agent clones the repository into the workspace that Jenkins manages for the job, under the agent remote root (`/home/master/nagios/workspace`). That root must exist and be writable by the agent user, otherwise Jenkins cannot create the job workspace and the checkout fails with `Failed to exec spawn helper`:

```sh
sudo mkdir -p /home/master/nagios/workspace
sudo chown -R master:master /home/master/nagios
```

Do not use the deployment directory that holds the secret files as the workspace. The Git plugin removes untracked files before checkout, which would delete the secrets. The secrets stay in `/home/master/cmr621_monitoring/secrets` and are read from there through `SECRETS_DIR`.
### Verifying the monitored hosts

The pipeline checks that the core actually knows every enabled device from the inventory. The helper script reads `bootstrap/inventory/devices.yml`, queries the Livestatus API of the core and compares the result:

```sh
docker compose exec monitoring python3 bootstrap/scripts/check_monitored_hosts.py \
  /omd/sites/demo/tmp/run/live bootstrap/inventory/devices.yml
```

The script exits with 1 when an enabled device is missing from the core, which fails the deployment and restores the previous image.
### Secrets during a pipeline run

Secret values stay on the server and are never copied into the workspace or printed. `compose.yaml` reads them from `${SECRETS_DIR:-./secrets}`, and the pipeline sets `SECRETS_DIR=/home/master/cmr621_monitoring/secrets` on the agent. The pipeline only checks that the two secret files and `secrets/.env` exist.

Keep the secret files readable by the deployment administrator only:

```sh
chmod 600 /home/master/cmr621_monitoring/secrets/omd_admin_password
chmod 600 /home/master/cmr621_monitoring/secrets/snmp_community
chmod 600 /home/master/cmr621_monitoring/secrets/.env
```

### Telegram build notifications

The pipeline reports its own build results to Telegram. The `post` block sends a message after every build, for successful, failed and aborted runs alike. The message contains the job name, the build number, the branch, the short commit hash, the build result and whether the build was deployed to the monitoring VM. The job runs with `skipDefaultCheckout()`, so the Checkout stage stores the branch returned by `checkout scm` in `GIT_BRANCH`; a multibranch job uses `BRANCH_NAME` instead. The `origin/` prefix is removed, and `unknown` is shown only when neither source nor Git itself reports a branch.

The bot token and the chat id come from the Jenkins credential store as two Secret text credentials:

| Credential ID | Content |
| --- | --- |
| [docs/runbook.md](docs/runbook.md) | deploy, rollback, rotation, lockout recovery, verifying the deployed state |
| [docs/ci-cd.md](docs/ci-cd.md) | the Jenkins pipeline, its stages, the branch policy, the scratch validation, the secrets during a run |
| [docs/checks.md](docs/checks.md) | the deployed checks, their commands and thresholds |
| [docs/inventory.md](docs/inventory.md) | the inventory schema, the rendering rules, the validations |
| [docs/planned-checks.md](docs/planned-checks.md) | the checks that are planned but not implemented, per device class |
| [docs/troubleshooting.md](docs/troubleshooting.md) | the known failure modes, their causes and the diagnostics |

The agent skills of this repository live in `.opencode/skills/`:
`cmr621-deploy` for deployments and recoveries, `cmr621-troubleshoot` for
diagnosing the running core, `cmr621-checks` for adding and modifying
checks, `cmr621-ipam-sync` for the IPAM synchronisation. OpenCode discovers
them automatically, and they are listed with their activation conditions in
`AGENTS.md`.

## Current implementation boundary

This bootstrap does not include Grafana, syslog, or long-term metrics
storage. Telegram is used for the monitoring alerts (the Naemon
notifications described in `docs/checks.md`) and, separately, for the
Jenkins build notifications. Every network device with an address is
enabled, the cameras remain disabled until they have an address.
Temperature and hardware checks are enabled only after confirming that the
devices expose the required sensors.
