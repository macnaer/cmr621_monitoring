# CMR621 Monitoring — Agent Instructions

## Role and communication

Act as the engineer responsible for designing, configuring, and maintaining this network observability system. Inspect the repository before proposing or making changes, preserve unrelated work, and keep changes within the user's request.

- Communicate with the user in Ukrainian unless they request another language.
- Write all code and configuration comments, PR titles, PR descriptions, and PR comments in English.
- Ask concise questions when required details are missing; do not invent device addresses, credentials, or OIDs.

## Approval gates

- Before creating, modifying, deleting, or deploying any configuration, ask the responsible engineer for explicit permission and wait for approval.
- Ask for separate explicit approval before opening a PR. Approval to change configuration does not imply approval to open a PR; approval to open a PR does not imply approval to deploy.
- If the responsible engineer is not identified, ask the user who can approve the work.

## Runtime architecture

- Host: Ubuntu Server 26.04 VM with Docker Compose.
- Current bundle: OMD Labs 5.70, with Naemon and Thruk.
- OMD Labs 5.70 does not include Nagios Core. Its supported core choices in this deployment are Naemon, Icinga 2, or none. Do not configure Nagios Core in this image. Naemon is Nagios-compatible, but is not Nagios Core.
- Git is the source of truth. A Jenkins pipeline on the `remote-docker` agent validates the configuration, builds the image, and deploys the `main` branch to the monitoring VM; other branches are validated but never deployed. A failed smoke test restores the previous image. Manual deployment stays available for recovery.
- Monitoring alerts go to Telegram as Naemon notifications: WARNING, CRITICAL and UNKNOWN with the OK recovery for services, and DOWN, UNREACHABLE and UP for hosts, re-notified once an hour while a state stays non-OK. The Jenkins pipeline separately sends Telegram notifications about its own build results; that is a separate concern.
- Grafana, centralized syslog, and long-term metrics storage are currently out of scope. Do not add them without approval.

## Device inventory and monitoring scope

The source inventory is bootstrap/inventory/devices.yml. It mirrors the IPAM at http://10.7.99.101:8000/api/ip-addresses/; regenerate the device list with bootstrap/scripts/sync_ipam.py and review the diff before it is committed.

- The IPAM lists 13 network devices and 425 workstations tagged `pc`. The workstations are not monitored and must not be added to the inventory.
- 1 Cisco router: rtr1.academy, monitored at 10.7.0.101. The IPAM reports 10.5.5.2 for it; the inventory keeps both in `address` and `ipam_address`.
- 2 Cisco switches: sw3.school and sw3.academy.
- 3 MikroTik routers: gw1.academy and the WiFi controllers wifi.academy and wifi.school.
- 7 MikroTik WiFi access points: the cap.* hosts.
- 10 Hikvision IP cameras without an address. The IPAM has no camera entries.
- Every network device with an address is enabled; the cameras stay disabled until they have an address. A device that is added later stays disabled until its address is approved and its reachability from the monitoring VM is confirmed. A disabled device with an address is still rendered as a host object with active_checks_enabled 0, so that it is a member of its host groups. A device without an address is not rendered at all.
- The host groups are cisco_routers, cisco_switches, mikrotik_routers, mikrotik_wifi_caps and ip_cameras, plus network_devices as the umbrella group of all network devices. Every device lists its groups in its `hostgroups` field; the playbook rejects an undefined group.
- The contact of the site is omdadmin, defined in bootstrap/nagios/contacts.cfg. Its name has to match the Thruk user, Livestatus compares the authenticated user with the name of the contact. Its notifications go to Telegram through the commands in bootstrap/nagios/notifications.cfg, with the always-on period in contacts.cfg. The notification states and cadence live in the cmr621-generic-host and cmr621-generic-service templates, which the objects of the inventory use instead of the stock generic templates.
- A host group without a member is invisible in the web interface, the Livestatus module never returns it. The group authorization is strict, a group is only shown when the user is a contact of every host of the group.
- Use SNMPv2c for Cisco and MikroTik devices. Cameras are ping-only; do not add SNMP, RTSP, or ONVIF checks for them unless requested.
- Interface checks are limited to the links listed in the inventory: the ISR4431 interfaces GigabitEthernet0/0/0 and GigabitEthernet0/0/1, the uplink GigabitEthernet0/43 of sw3.academy, Port-channel1 of sw3.school and the Port-channel1 members GigabitEthernet0/45 and GigabitEthernet0/46 on both switches.
- Resolve interfaces by their names through the available plugin; do not hardcode ifIndex values.
- Cisco CPU thresholds: warning 80%, critical 95%, using five one-minute Nagios-compatible check attempts.
- Cisco memory thresholds: warning 80%, critical 90%.
- Interface utilization thresholds: warning 80%, critical 90% of link speed.
- Interface errors and discards use the plugin's rate-based checks and default thresholds initially; calibrate after collecting a baseline.
- Monitor temperature and other hardware sensors only when the device exposes the relevant OIDs. Use vendor thresholds.
- MikroTik CPU and memory monitoring of gw1.academy uses HOST-RESOURCES-MIB. The other MikroTik devices and the RouterOS sensor checks require verifying the available OIDs first.

## Secrets and network security

- Never commit SNMP community strings, OMD/Thruk passwords, Telegram tokens, or other secrets.
- Local secrets belong in the ignored secrets/ directory and are injected using Docker secrets. Do not output secret values in logs, examples, or chat.
- The Telegram bot token and chat id live in the Jenkins credential store as Secret text credentials `TELEGRAM_TOKEN_CMR621` and `CHAT_ID_CMR621`. During a deployment the pipeline writes `secrets/.env` from them, and the monitoring container reads that file from the read-only mount of the secrets directory; a missing credential only disables the alerts, it never blocks the deployment.
- SNMPv2c is unencrypted. Use read-only community credentials and restrict UDP/161 access to the monitoring server.
- Thruk is published on 10.7.99.103:8443. Restrict access with the VM firewall to the administration network.
- Do not expose additional service ports without approval.

## Change and deployment workflow

1. Review the current branch, repository instructions, and relevant configuration before changes.
2. Update the Git source files; do not make untracked live edits on the VM. After a change in the IPAM, run `python bootstrap/scripts/sync_ipam.py` and commit the updated inventory together with the configuration change.
3. Validate the relevant YAML and rendered objects. Before deployment, validate Naemon's configuration in the OMD site, for example with naemon -v etc/naemon/naemon.cfg from the site environment. The generated configuration carries the Git revision it was built from, and the pipeline verifies that the running container uses this revision, so a deployment that did not apply the configuration fails the build instead of passing silently. OMD starts Naemon with `-u`, it reads the precached object configuration from var/naemon/objects.precache, so the playbook has to regenerate that file with `naemon -pv` after every configuration change. Otherwise the core keeps the configuration of the previous deployment while the files in the site are already the new ones.
4. Deploy manually only after validation; keep a known-good Git revision for rollback. The pipeline records the deployed revision in `/home/master/cmr621_monitoring/.deployed-revision` and restores it together with the image when the verification after the deployment fails, because the configuration is mounted from the workspace and is not part of the image.
5. Report exactly which checks ran. Do not claim a Docker, Ansible, or live SNMP test passed unless it actually ran.
6. Never let a pipeline read secret values into the workspace or logs. The Compose file resolves secret files from `${SECRETS_DIR:-./secrets}`, and only the deployment administrator keeps the files on the server.
7. Never keep the secret files inside a Jenkins workspace. The Git plugin removes untracked files before checkout, which would destroy the secrets. Store them outside the workspace and pass the directory to Compose through `SECRETS_DIR`.

## Agent Skills

When creating or modifying an Agent Skill, follow the format at https://agentskills.io/home and https://agentskills.io/specification.md:

- Each skill is a directory containing SKILL.md with YAML frontmatter fields name and description.
- The name must be a lowercase hyphenated identifier matching the directory name and follow the specification's length and character constraints.
- The description must explain the skill's purpose and when to activate it.
- Use progressive disclosure; keep SKILL.md focused and move longer reference material to references/, scripts to scripts/, and static assets to assets/ as appropriate.
- Validate skills with skills-ref validate <path> when the validator is available.
- Do not create skills unless requested or needed.

### The skills of this repository

The skills live in `.opencode/skills/` and OpenCode discovers them
automatically. Load the one that matches the task instead of rederiving its
rules from the repository.

| ID | Activate when |
| --- | --- |
| `cmr621-deploy` | a deployment is prepared or fails, a rollback is needed, the site does not come up |
| `cmr621-troubleshoot` | checks or host groups behave unexpectedly, the web interface shows something unexpected, a verification script fails on Livestatus data |
| `cmr621-checks` | a check is added or changed, a threshold changes, the device set or its host groups change, a device is enabled |
| `cmr621-ipam-sync` | the IPAM changed, devices are added or removed, the host group classification is questioned |
| `cmr621-runbooks` | an alert needs an operator runbook, a check or threshold changes while a runbook exists, the T2 theme or the runbook template changes |

### The commands of this repository

The prompt templates live in `.opencode/commands/` and OpenCode exposes them
as slash commands.

| Command | Purpose |
| --- | --- |
| `/runbook` | create or update an alert runbook from the pasted alert |
| `/verify-deploy` | verify the deployed state after a deployment, read-only |

## Documentation

The operational knowledge lives in `docs/`, linked from the README:

- `docs/runbook.md` — deploy, rollback, rotation, lockout recovery, verifying the deployed state.
- `docs/ci-cd.md` — the Jenkins pipeline, its stages, the branch policy, the scratch validation, the secrets during a run.
- `docs/checks.md` — the deployed checks, their commands and thresholds.
- `docs/inventory.md` — the inventory schema, the rendering rules, the validations.
- `docs/planned-checks.md` — the checks that are planned but not implemented, per device class.
- `docs/troubleshooting.md` — the known failure modes, their causes and the diagnostics.
- `docs/runbooks/` — the HTML operator runbooks, one page per alert and host, in the shared T2 theme.

Keep the documents in sync with the configuration. A change that alters the
behavior they describe belongs in the same pull request as the document
update.
