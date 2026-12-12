---
name: cmr621-checks
description: Add or modify monitoring checks for the CMR621 devices. Use when a check is added or changed, when a threshold changes, when the device set or its host groups change, or when a device is enabled for monitoring.
---

## Workflow

1. Confirm the SNMP objects on the device before fixing any threshold. Do
   not invent OIDs, read them from the device; the walk commands per vendor
   are in `references/wiring.md`. The HOST-RESOURCES-MIB objects of
   gw1.academy, the other MikroTik devices and the wireless state of RouterOS
   7 are explicitly not confirmed yet.
2. Wire the check through the three files, in this order:
   `bootstrap/nagios/commands.cfg` for the command,
   `bootstrap/templates/devices.cfg.j2` for the service,
   `bootstrap/inventory/devices.yml` for the thresholds.
   The details are in `references/wiring.md`.
3. Respect the rendering rules of the inventory: a device without an address
   is not rendered, a device that is not enabled is rendered with
   `active_checks_enabled 0`, see `../../../docs/inventory.md`.
4. The planned checks and their prerequisites are in
   `../../../docs/planned-checks.md`. Implement from that list instead of
   inventing new checks, and keep the document in sync when a planned check
   becomes live.

## Rules

- Cameras are ping only. No SNMP, RTSP or ONVIF checks for them unless the
  addresses exist and the owner asks for them.
- Interfaces are resolved by name through the plugin, never by a hardcoded
  ifIndex. Only the interfaces listed in the inventory receive checks.
- Thresholds come from the vendor where the vendor defines them, temperature
  among them. Where no vendor threshold exists, calibrate against a baseline
  and say so in the inventory.
- The playbook rejects an undefined host group and a duplicate host name, so
  a new group has to be defined in
  `bootstrap/nagios/hostgroups.cfg` first.
- Notification settings live in `bootstrap/nagios/notifications.cfg`: the
  alerting states of the `cmr621-generic-*` templates and the two Telegram
  commands. Keep new checks on the `cmr621-generic-*` templates so they
  inherit the alerting.
- A service that can raise an alert needs an operator runbook in
  `../../../docs/runbooks/`, created with the `cmr621-runbooks` skill in the
  same pull request. A runbook that contradicts the deployed object is worse
  than none.
