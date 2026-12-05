# CMR621 Network Monitoring

Initial Docker-based implementation for the CMR621 network monitoring system.

## Stack

- Host: Ubuntu Server 26.04 VM with Docker Compose.
- Runtime: OMD Labs 5.70 container, configured to use Naemon and Thruk.
- Configuration source of truth: this Git repository.
- CI: a Jenkins pipeline on the remote-docker agent deploys the main branch to the monitoring VM.
- Notifications: monitoring alerts to Telegram are intentionally deferred to the final implementation phase. The Jenkins pipeline already reports its own build results to Telegram.
- Grafana and centralized syslog are out of scope for the current deployment.

The OMD image bundles optional tools, but this project exposes only its HTTPS web endpoint and configures Naemon with Thruk as the default UI. OMD Labs 5.70 does not include Nagios Core; Naemon is the supported Nagios-compatible core in this image. The container is Debian-based; the VM host remains Ubuntu Server 26.04.

## Monitored devices

The inventory is in `bootstrap/inventory/devices.yml` and mirrors the IPAM at `http://10.7.99.101:8000/api/ip-addresses/`. The IPAM holds the network devices; the workstations it lists with the tag `pc` are not monitored and are not part of the inventory.

- 1 Cisco router, `rtr1.academy`, monitored at `10.7.0.101`.
- 2 Cisco switches, `sw3.school` and `sw3.academy`.
- 3 MikroTik routers, `gw1.academy` and the WiFi controllers `wifi.academy` and `wifi.school`.
- 7 MikroTik WiFi access points, the `cap.*` hosts.
- 10 Hikvision IP cameras.

Only `rtr1.academy` is enabled. The other addresses come from the IPAM, but they are not yet approved for monitoring, so every other entry stays disabled. Do not enable an entry before its reachability from the monitoring VM has been confirmed.

Every device with an address becomes a host object in the generated configuration, so that it is a member of its host groups. The devices that are not enabled carry `active_checks_enabled 0`, they are known to the core but are not checked. Such a host shows up as `UP` in the web interface with `never` as its last check, the note of the host says that its checks are not enabled yet.

The devices without an address are not rendered at all, because Naemon requires an address for a host. The ten camera placeholders stay out of the configuration until their addresses are known.

The IPAM reports `10.5.5.2` for `rtr1.academy` while the monitoring uses `10.7.0.101`. The router answers on both addresses, so the inventory keeps the monitored address in `address` and records the IPAM address in `ipam_address`.

The current generated configuration supports ICMP host checks and an SNMPv2c uptime service for enabled network devices. Cameras use ICMP only. Cisco devices also receive CPU and memory checks. The enabled ISR4431 receives checks for status, utilization, errors, and discards on the two listed interfaces. MikroTik CPU/memory and hardware sensor checks remain pending validation against the devices' available OIDs.

Only these ISR4431 interfaces are in scope for interface checks:

- `GigabitEthernet0/0/0`
- `GigabitEthernet0/0/1`

Initial thresholds recorded in the inventory:

- CPU: warning 80%, critical 95%, sustained for 5 minutes.
- Memory: warning 80%, critical 90%.
- Interface utilization: warning 80%, critical 90% of link speed.
- Temperature thresholds must come from the device vendor where available.
- Errors and discards are evaluated using the check_nwc_health plugin's rate-based checks and default thresholds; tune these after observing a baseline.
- CPU checks use five one-minute Nagios attempts to avoid alerting on a brief spike.

## Host groups

The Naemon host groups are defined in `bootstrap/nagios/hostgroups.cfg`. Every device in the inventory lists the groups it belongs to in its `hostgroups` field.

| Host group | Members | Rule |
| --- | --- | --- |
| `network_devices` | 13 | every network device |
| `cisco_routers` | 1 | the IPAM tags `cisco` and `router` |
| `cisco_switches` | 2 | the IPAM tags `cisco` and `switch` |
| `mikrotik_routers` | 3 | the IPAM tags `mikrotik` and `router` |
| `mikrotik_wifi_caps` | 9 | the IPAM tags `mikrotik` and `WI-FI` |
| `ip_cameras` | 0 | the IPAM tags `camera` or `hikvision` |

`wifi.academy` and `wifi.school` are MikroTik WiFi controllers that also route, so they belong to `mikrotik_routers` and to `mikrotik_wifi_caps` at the same time.

The IPAM currently holds no camera entries, so `ip_cameras` stays empty until the cameras are registered in the IPAM with a camera tag, or their addresses are added to the inventory.

The playbook validates that every host group a device references is defined and that no host name is used twice.

### Why a host group can be invisible in the web interface

Two rules of the Livestatus module decide which host groups the web interface shows:

- A host group without a member is never shown. The membership is built from the host objects of the core, so a group fills up as soon as a device of the group becomes a host object.
- The group authorization is `strict` by default. A group is only shown when the logged in user is a contact of every host of the group. The contact of the site is `omdadmin`, the same name as the Thruk user, and it is defined in `bootstrap/nagios/contacts.cfg`. Its notifications are disabled, the Telegram notifications are still deferred.

Naemon requires the notification commands and the notification periods for every contact, no matter whether its notifications are enabled. The contact uses two no-op commands and an always-on period from the same file. They exist only to satisfy the configuration check. When the Telegram notifications are implemented, the no-op commands are replaced.

So the groups of the devices that are not enabled yet are visible with their members, while a group without any host object, `ip_cameras` for now, stays hidden until the cameras have an address.

## IPAM synchronisation

`bootstrap/scripts/sync_ipam.py` compares the inventory with the IPAM:

```sh
python bootstrap/scripts/sync_ipam.py
```

It prints the devices of the IPAM grouped by their host group and the differences to the inventory. The exit code is 0 when the inventory matches the IPAM and 1 when it does not, so the script can be used as a check as well.

`--emit` prints the YAML fragment for the devices that are missing from the inventory, ready to be pasted into `bootstrap/inventory/devices.yml`. Devices that are already in the inventory are skipped.

After a change in the IPAM, run the script, update the inventory and open a pull request. The inventory stays the source of truth for the monitoring configuration; the IPAM only provides the device list.

## Planned checks

The checks that are planned but not implemented yet are described per device class in [docs/planned-checks.md](docs/planned-checks.md): the Cisco edge router, the Cisco switches, the MikroTik router and the WiFi devices. Every planned check names the MIB it relies on, the state it reports and what has to be confirmed on the device before its thresholds are fixed. The document also carries the order of implementation and the open items, the routing session with the ISP among them.

## Prerequisites

Create two local secret files before starting Compose. Never commit them:

- `secrets/omd_admin_password` — password for the OMD/Thruk administrator.
- `secrets/snmp_community` — the read-only SNMPv2c community configured on the network devices.

The SNMP file contains only the exact community configured on the devices, on one line, without quotes or a `COMMUNITY=` prefix. Example format only — replace this placeholder and do not use it as a real credential:

```text
replace-with-the-existing-read-only-community
```

Generate the administrator password on the Docker VM and save only the password string in the file:

```sh
mkdir -p secrets
openssl rand -base64 36 | tr -d '\n' > secrets/omd_admin_password
chmod 600 secrets/omd_admin_password
```

The file must contain one line with the password itself, without quotes or a variable name. For example, its format is `one-random-password-string` — do not use that literal example as a real password. The SNMP file should likewise contain only the existing read-only community string on one line.

The initial SNMP command uses one shared community for Cisco and MikroTik devices. If their communities differ, add named credential profiles before enabling the affected devices. Use a high-entropy community containing only letters, digits, periods, underscores, or hyphens; SNMPv2c sends it unencrypted on the network.

No credentials are committed. The private management IP for `rtr1.academy` is intentionally recorded in the inventory; SNMP secrets remain in ignored local files.

## Start the stack

The HTTPS port is bound to the Docker server management address `10.7.99.103` on port `8443`. Restrict access to this port with the VM firewall so only the administration network can reach it.

From the repository root:

1. Create the two secret files described above.
2. Run `docker compose build` once to add `htpasswd` (from `apache2-utils`) to the image.
3. Run `docker compose up -d`.
4. Open `https://10.7.99.103:8443/demo/`.

The image uses a self-signed TLS certificate by default, so the browser will show a certificate warning until a trusted certificate/reverse proxy is configured. The named Docker volume `omd-sites` persists OMD configuration and state.

## Web UI access

- URL: `https://10.7.99.103:8443/demo/`
- User: `omdadmin`
- Password: **not stored in this repository.** The value lives in `secrets/omd_admin_password` on the monitoring VM, and the Ansible playbook applies it to the site on every container start.

Generate or rotate the password on the VM:

```sh
NEW=$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 24)
printf '%s' "$NEW" | sudo tee /home/master/cmr621_monitoring/secrets/omd_admin_password >/dev/null
sudo chmod 600 /home/master/cmr621_monitoring/secrets/omd_admin_password
echo "$NEW"
sudo docker compose up -d --force-recreate
```

Verify the current password without printing it:

```sh
sudo docker compose exec monitoring su - demo -c 'htpasswd -vb /omd/sites/demo/etc/htpasswd omdadmin "$(cat /run/secrets/omd_admin_password)"'
```

### Recovering access after a lockout

Thruk locks an account after ten failed logins and keeps the lock until the stored state is removed, so a correct password is rejected in the meantime. Clear the lock with:

```sh
sudo docker compose exec monitoring su - demo -c 'rm -f /omd/sites/demo/var/thruk/users/omdadmin'
```

After that, log in with the user name and the current password.

## Configuration workflow without CI

1. Make approved changes in Git; do not edit the live Naemon configuration independently on the VM.
2. On the VM, pull the approved commit.
3. Validate the Naemon configuration before restarting the core: `docker compose exec monitoring su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'`. The runtime configuration lives in `tmp/naemon/naemon.cfg` and uses paths relative to the site home, so the command has to run from that directory. The raw file in `etc/naemon/naemon.cfg` only holds the site overrides and cannot be validated on its own.
4. Restart the core after a successful validation: `docker compose exec monitoring su - demo -c 'omd restart naemon'`.
5. Review the Thruk UI and container logs.

The OMD startup playbook applies the tracked inventory and configuration when the container starts. Keep a known-good Git commit available for rollback.

## CI/CD with Jenkins

The `Jenkinsfile` in the repository root describes the pipeline. It runs on the `remote-docker` agent, which is the monitoring VM, so the container is rebuilt and restarted in place.

Pipeline stages:

1. Checkout the repository on the agent.
2. Verify the agent: Docker, Docker Compose, and the presence of both secret files.
3. Validate the Compose file and parse the Ansible playbook and inventory YAML.
4. Check that the built commit belongs to `main`.
5. Keep the currently running image as the rollback image.
6. Build the image.
7. Run an Ansible syntax check inside the built image.
8. Run the whole playbook in a scratch container against the demo site of the image. The container is thrown away, the production volume is not touched. A broken configuration fails the build here, before the production deployment.
9. Deploy with `docker compose -p cmr621_monitoring up -d --force-recreate`, wait until the OMD site reports the core as running, and verify it: container state, OMD status, validation of the runtime Naemon configuration, the list of hosts known to the core, an HTTPS request to the Thruk endpoint, and the check that the running configuration really comes from the deployed revision.

The scratch container of stage 8 gets the two secret files mounted read-only, because the playbook reads them. The values do not reach the workspace or the log, the playbook tasks that touch them run with `no_log`.

Only commits that belong to `main` are deployed. The check uses the branch name when the job runs as a multibranch pipeline and `git merge-base --is-ancestor HEAD origin/main` otherwise, because the branch condition does not apply to a plain Pipeline job. If the verification after the deployment fails, the pipeline restores the rollback image and the previous configuration in the same stage, see the next section.

### Verifying the applied configuration

The configuration has to reach the core in two steps, and both of them are checked.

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

Secret values stay on the server and are never copied into the workspace or printed. `compose.yaml` reads them from `${SECRETS_DIR:-./secrets}`, and the pipeline sets `SECRETS_DIR=/home/master/cmr621_monitoring/secrets` on the agent. The pipeline only checks that both files exist.

Keep the secret files readable by the deployment administrator only:

```sh
chmod 600 /home/master/cmr621_monitoring/secrets/omd_admin_password
chmod 600 /home/master/cmr621_monitoring/secrets/snmp_community
```

### Telegram build notifications

The pipeline reports its own build results to Telegram. The `post` block sends a message after every build, for successful, failed and aborted runs alike. The message contains the job name, the build number, the branch, the short commit hash, the build result and whether the build was deployed to the monitoring VM. The job runs with `skipDefaultCheckout()`, so the Checkout stage stores the branch returned by `checkout scm` in `GIT_BRANCH`; a multibranch job uses `BRANCH_NAME` instead. The `origin/` prefix is removed, and `unknown` is shown only when neither source nor Git itself reports a branch.

The bot token and the chat id come from the Jenkins credential store as two Secret text credentials:

| Credential ID | Content |
| --- | --- |
| `TELEGRAM_TOKEN_CMR621` | the Telegram bot token |
| `CHAT_ID_CMR621` | the chat id that receives the messages |

The pipeline binds them to the variables `TELEGRAM_TOKEN_CMR621` and `TELEGRAM_CHAT_ID_CMR621`.

`secrets/.env` keeps the same two values as a local copy for the deployment administrator, under the keys `TELEGRAM_TOKEN_CMR621` and `TELEGRAM_CHAT_ID_CMR621`. The pipeline never reads that file, so create or update both Jenkins credentials whenever the values change.

The notification never influences the build result. A missing credential, a wrong token or an unreachable Telegram API only adds a `Telegram notification failed` warning to the build log.

The token is not passed as a command line argument. The request URL is written to a temporary file with mode 0600 and handed to curl through `--config`; the file is removed when the step ends, also when the request fails.

The `Verify agent` stage checks that curl is available on the agent host, because the notification runs on the host and not inside the monitoring container. A missing curl only produces a warning there and never blocks the build.


## Current implementation boundary

This bootstrap does not include monitoring alerts to Telegram, Grafana, syslog, or long-term metrics storage. Telegram is used only for the Jenkins build notifications. Only `rtr1.academy` is enabled; other device checks remain disabled pending their management IPs. Temperature/hardware checks will be enabled only after confirming that the devices expose the required sensors. Telegram must be integrated only after the checks and recovery behavior have been accepted.
