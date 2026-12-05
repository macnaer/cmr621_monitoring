---
name: cmr621-ipam-sync
description: Synchronize the CMR621 inventory with the IPAM device list. Use when the IPAM changed, when devices are added or removed, when the host group classification is questioned, or when the inventory and the IPAM have to be compared.
---

## Workflow

1. Run the comparison and review the output before touching the inventory:

   ```sh
   python bootstrap/scripts/sync_ipam.py
   ```

   The exit code is 0 when the inventory matches the IPAM and 1 when it
   does not, so the script can also be used as a check. The differences are
   reported per kind: a missing device, a changed address, changed tags,
   changed host groups, a device that is not in the IPAM anymore.

2. Add the missing devices with the emitted fragment, reviewed by hand:

   ```sh
   python bootstrap/scripts/sync_ipam.py --emit
   ```

   The fragment is a starting point, not a final entry: the `alias` deserves
   a readable description and a new device stays `enabled: false` until its
   address is approved for monitoring.

3. Commit the updated inventory together with the configuration change it
   belongs to and open a pull request. The inventory stays the source of
   truth for the monitoring configuration; the IPAM only provides the
   device list.

## The classification rules

A device belongs to a host group when it carries every tag of the rule:

| Host group | Tags |
| --- | --- |
| `cisco_routers` | `cisco` and `router` |
| `cisco_switches` | `cisco` and `switch` |
| `mikrotik_routers` | `mikrotik` and `router` |
| `mikrotik_wifi_caps` | `mikrotik` and `WI-FI` |
| `ip_cameras` | `camera` or `hikvision` |

Every network device additionally belongs to `network_devices`. A WiFi
controller that also routes carries both `router` and `WI-FI`, so it lands
in `mikrotik_routers` and `mikrotik_wifi_caps` at the same time, which is
intended.

## Rules

- The workstations, the records tagged `pc`, are not monitored and are not
  part of the inventory. The script filters them out.
- Do not invent addresses. A device without an address stays out of the
  rendered configuration, an entry is enabled only after its reachability
  from the monitoring VM is confirmed.
- The IPAM data quality is part of the review. Known issues today:
  `gw1.academy` carries the tag `ios` although it is a MikroTik, and the
  IPAM holds no camera entries at all, so `ip_cameras` stays empty until the
  cameras are registered with a camera tag.
- The monitored address and the IPAM address may differ, `rtr1.academy` is
  the example. The script reports it as a note, the inventory keeps both in
  `address` and `ipam_address`.
