# DHCP pool usage integration plan

## Offline check

`bootstrap/plugins/check_dhcp_pool_usage.py` evaluates the explicitly selected
pools. Its separate data adapter, `bootstrap/plugins/dhcp_pool_source.py`, reads
a UTF-8 JSON array from standard input or a local file supplied with
`--snapshot`. Both modules use the Python standard library.

```sh
printf '%s\n' '[{"name":"fixture-a","capacity":200,"used":160}]' |
  python3 bootstrap/plugins/check_dhcp_pool_usage.py \
    --pool fixture-a --warning 80 --critical 100
python3 -B -m unittest discover -s tests -v
```

The example uses synthetic counts and test thresholds. The check requires both
integer thresholds in the range `1 <= warning < critical <= 100` and compares
them inclusively against the exact utilization ratio. Repeat `--pool` for each
expected pool. Use a unique name of 1–80 ASCII letters, digits, dots,
underscores or hyphens. A future collector can map provider names that contain
other characters to stable identifiers shared with the inventory.

Each record carries the pool name, its effective address capacity and the
number of distinct addresses in that capacity that are currently unavailable
for allocation. Both counts must be integers, with positive capacity and
`0 <= used <= capacity`. An empty response marks every expected pool as missing.
Records with valid names outside the selected set do not affect utilization.
An unreadable snapshot, invalid JSON or invalid CLI input yields `UNKNOWN`.
A missing, duplicate or invalid expected record also yields `UNKNOWN`. For a
partial response the overall state is `CRITICAL` if any unambiguous pool is
critical, then `UNKNOWN` if any data is missing or invalid, then `WARNING` if
any pool crosses the warning threshold, and `OK` otherwise. The output includes
the pool details and data errors on one line.

## Map the Wi-Fi networks to their DHCP servers

| Inventory host | Evidence needed | Integration decision |
| --- | --- | --- |
| `wifi.academy` | Academy SSIDs and VLANs, DHCP server or relay for each segment, and authoritative pool names | Enable only the approved academy pools once their source is confirmed |
| `wifi.school` | School SSIDs and VLANs and their DHCP server or relay mapping, including any pool shared with the academy | Add coverage only if the instructor includes the school in scope |

Request a sanitized topology or config excerpt from the instructor. For
RouterOS, the DHCP server and relay tables can link each VLAN to the device
that allocates addresses and to the relevant pool. A Wi-Fi controller's
management address is evidence of its inventory identity only. If multiple
networks share one address pool, model the pool once under the agreed
monitoring host. Confirm the host used for the Naemon service and resolve the
source independently of that host's address.

## Choose the source and connect it to Naemon

1. Verify the provider can report effective capacity and current utilization
   for each agreed pool. Use SNMPv2c if both values can be established from
   confirmed objects for that pool. If RouterOS SNMP coverage is insufficient,
   ask the instructor whether a read-only RouterOS interface can expose the
   pool ranges and current allocations. For a different DHCP platform, use
   its approved read interface. Validate the data model against sanitized
   samples, including reservations, shared ranges and overflow pools.
2. Add a collector for that approved source using the same normalized data
   contract. Apply a request deadline below the Naemon timeout. A failed
   retrieval must yield `UNKNOWN`. If the collector publishes snapshots,
   write them atomically and check freshness so a failed refresh cannot report
   stale `OK`. Read any required credentials from approved runtime secret
   files and keep them out of the inventory, arguments and output.
3. After configuration approval, install the entry point and its importable
   adapter together in the OMD site's local plugin directory through
   `bootstrap/playbook.yml`. Add a dedicated command in
   `bootstrap/nagios/commands.cfg` and a conditional service in
   `bootstrap/templates/devices.cfg.j2`. Store approved thresholds, pool
   identifiers and source references in `bootstrap/inventory/devices.yml`.
   Validate them before rendering and emit the service only for explicitly
   configured, enabled hosts with an approved address. Use
   `cmr621-generic-service` and the inventory contact `omdadmin` to inherit
   the configured Telegram notifications and recovery behavior.
4. Update the check and inventory documentation and add the matching operator
   runbook. Test rendering with synthetic inventory for each hosting scenario.
   Validate the resulting objects and precache in isolated OMD with dummy
   secrets. Use Jenkins only if the required validation cannot be completed
   locally and its use has been approved.

## Pending decisions

- Instructor confirmation of the school scope, the real DHCP servers and
  pools, the reporting host for each check, and the semantics of capacity and
  occupancy for allocations and reservations.
- Approved read-only source and sanitized samples. Obtain separate permission
  before any query to equipment. Agree on credentials handling and access if
  the selected protocol requires it.
- Production warning and critical percentages, normal check and retry
  intervals, and maximum check attempts. Use observed utilization to
  calibrate thresholds when vendor thresholds are unavailable.
- Explicit approval to modify shared configuration. PR, push, merge and
  deployment require their corresponding approvals.
