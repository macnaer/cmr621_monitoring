# Checks

The reference of the checks that are implemented. A check is active on the
monitoring VM only after its revision is merged to `main` and deployed by the
pipeline. The checks that are planned but not implemented yet are in
[planned-checks.md](planned-checks.md).

## The check set

Every enabled device receives the host alive check, an ICMP check through
the `generic-host` template. Every enabled network device additionally
receives the SNMP agent and uptime check, which proves that the SNMP agent
answers with the configured community and reports a recent re-initialization
of the device.

| Check | Command | Device class | Thresholds |
| --- | --- | --- | --- |
| Default route and next hop reachability | `check_default_route_cmr621` | `rtr1.academy` only | 4 attempts, 1-minute retry (proposed) |
| Host alive | `check-host-alive` | every enabled device | 3 attempts |
| SNMP agent and uptime | `check_snmp_sysuptime_cmr621` | enabled network devices | critical below 600 s (60000 TimeTicks), 3 attempts |
| CPU load | `check_nwc_cpu_cmr621`, `check_mikrotik_cpu_cmr621` | enabled Cisco devices and `gw1.academy` | warning 80%, critical 95% |
| Memory usage | `check_nwc_memory_cmr621`, `check_mikrotik_memory_cmr621` | enabled Cisco devices and `gw1.academy` | warning 80%, critical 90% |
| Hardware health | `check_nwc_hardware_health_cmr621` | enabled Cisco switches | the thresholds of the vendor, read by the plugin |
| STP topology changes | `check_stp_changes_cmr621` | enabled Cisco switches | per VLAN: warning above 6 changes in 60 min, critical when new changes keep arriving in 3 checks in a row |
| Interface status | `check_nwc_interface_status_cmr621` | the interfaces of the inventory | expected up |
| Interface utilization | `check_nwc_interface_usage_cmr621` | the interfaces of the inventory | warning 80%, critical 90% of the link speed |
| Interface errors | `check_nwc_interface_errors_cmr621` | the interfaces of the inventory | the plugin defaults, calibrated later |
| Interface discards | `check_nwc_interface_discards_cmr621` | the interfaces of the inventory | the plugin defaults, calibrated later |

## SNMP agent and uptime

The command `check_snmp_sysuptime_cmr621` queries `sysUpTime.0`
(`1.3.6.1.2.1.1.3.0`) over SNMPv2c and compares the value with the critical
range `60000:`. The number is the critical threshold in TimeTicks, 1/100
second, so the configured 600 seconds become 60000 ticks. The template
computes it from `thresholds.uptime.critical_seconds`:

    check_command check_snmp_sysuptime_cmr621!60000

The state is OK at 60000 ticks or more and CRITICAL below 60000 ticks. No
warning state is used. `check_snmp` returns UNKNOWN when `snmpget` fails or
returns no numeric value before the plugin watchdog expires, for example
`External command error: Timeout: No Response from ...`.

In `check_snmp` 2.4.0 the plugin runs `snmpget` under an internal watchdog of
`timeout_interval * retries + 5` seconds, 30 seconds with the configured
`-t 5` and the default five retries. If the watchdog expires first, the plugin
kills `snmpget` and exits CRITICAL with `CRITICAL - Plugin timed out while
executing system call`, without performance data. This is a plugin timeout,
not a detected restart. If the plugin itself exceeds the service check timeout
of the core, Naemon reports its own timeout message and applies
`service_check_timeout_state`, CRITICAL by default; this result also carries
no uptime value.

The plugin output and the performance data carry the raw TimeTicks, for
example:

    SNMP OK - uptime 14096763 | uptime=14096763;;60000:
    SNMP CRITICAL - uptime 12345 | uptime=12345;;60000:

The service runs on every enabled network device; all 13 devices have an SNMP
profile today. The cameras are outside the SNMP scope: they are disabled and
have no address today, so they are not rendered and receive no checks. Once
they are enabled and addressed, they will receive the ICMP host check only.

**Status:** implemented and deployed. The `SNMP agent and uptime` service and
the 600-second threshold are present in the current production deployment.
The service state reports the SNMP response and uptime of each device; it is
not an overall health check of that device.

The check has these limits:

- `sysUpTime` is the time since the last re-initialization of the SNMP
  management subsystem, not a guaranteed device uptime. A restart of the SNMP
  agent alone produces the same result. The check detects a recent
  re-initialization, it does not establish the cause.
- The 32-bit TimeTicks counter wraps after about 497 days. The stateless
  threshold then sees a small value and reports a false CRITICAL until the
  counter passes 60000 ticks again, at most ten minutes. This is accepted, the
  check keeps no state.
- The service checks every five minutes and has three attempts one minute
  apart. While SNMP is reachable, the first check after a restart runs within
  five minutes and the third within seven, so the plugin returns CRITICAL
  while the uptime is still below ten minutes. This guarantee does not apply
  while SNMP is unavailable. A check interval of ten minutes or more can miss
  a restart even when SNMP is reachable.
- If SNMP is unavailable during the checks in the first ten minutes after a
  restart, those checks return UNKNOWN or a plugin timeout CRITICAL, and the
  restart can be missed. The next successful check may already see an uptime
  of 600 seconds or more, so an outage shorter than ten minutes can be enough,
  depending on when the scheduled checks fall.
- `check_snmp` requires a numeric value but does not validate the TimeTicks
  type or the 0 to 2^32-1 range. A numeric but out-of-range response would be
  evaluated as a number. SNMP encodes `sysUpTime` as an unsigned 32-bit
  TimeTicks, so this is not expected.

Every network device with an address is enabled. The CPU and memory checks
run on the Cisco devices and on the MikroTik router `gw1.academy`. The other
MikroTik devices receive the host alive and the SNMP agent and uptime checks
until their resource objects are confirmed. The cameras stay disabled, they
have no address yet. The interfaces in scope
are resolved by name through the plugin, never by a hardcoded ifIndex:

| Device | Interface | Role |
| --- | --- | --- |
| `rtr1.academy` | `GigabitEthernet0/0/0` | uplink to the ISP |
| `rtr1.academy` | `GigabitEthernet0/0/1` | LAN, link to `sw3.academy` |
| `sw3.academy` | `GigabitEthernet0/43` | uplink to `rtr1.academy` |
| `sw3.school` | `Port-channel1` | EtherChannel to `sw3.academy`, the only path of the switch to the router |
| `sw3.school` | `GigabitEthernet0/45`, `GigabitEthernet0/46` | members of `Port-channel1`, the loss of one member is the loss of the redundancy |
| `sw3.academy` | `GigabitEthernet0/45`, `GigabitEthernet0/46` | members of `Port-channel1` to `sw3.school`, the loss of one member is the loss of the redundancy |

The STP check is the plugin `bootstrap/plugins/check_stp_changes_cmr621.py`,
which the playbook installs into `/omd/sites/demo/local/lib/nagios/plugins`.
It reads the operational VLANs from CISCO-VTP-MIB and, per VLAN, the
BRIDGE-MIB counter `dot1dStpTopChanges` through the Cisco community indexing
`<community>@<vlan>`, because PVST+ runs one spanning tree per VLAN. It keeps
the samples of the last 60 minutes in
`/omd/sites/demo/var/check_stp_cmr621/<address>.json` and counts the changes
per VLAN in that window. A burst that stopped keeps the warning until it
leaves the window, the check turns critical only while new changes keep
arriving. The first check only records a baseline, a counter that went down
after a restart resets it, and a VLAN that does not answer keeps its previous
samples. All SNMP requests share a deadline of 40 seconds. A VLAN without
active ports has no STP instance and is only counted in the output. The thresholds in
`bootstrap/inventory/devices.yml` are starting values, calibrate them from
the per VLAN performance data.

The CPU checks use five one-minute attempts, so that a brief spike does not
raise an alert. The errors and discards checks are rate based, they compare
counters over the check interval; their thresholds stay at the plugin
defaults until a baseline has been observed.

## CPU load and memory usage

The Cisco devices use `check_nwc_health` with its automatic vendor detection.
The MikroTik router `gw1.academy` uses the same plugin with
`--servertype=generic_hostresources`, because RouterOS does not expose the CPU
load and the memory usage through MIKROTIK-MIB (`1.3.6.1.4.1.14988`). It
publishes them through the standard HOST-RESOURCES-MIB:

- CPU: `hrProcessorLoad` (`1.3.6.1.2.1.25.3.3.1.2`), one row per processor.
- Memory: the `hrStorageTable` row whose `hrStorageType` is `hrStorageRam`;
  the usage is `hrStorageUsed / hrStorageSize` of that row.

The plugin selects the processor rows and the RAM row itself, the
configuration contains no index or OID. The CPU service has five one-minute
attempts, the memory service has three attempts five minutes apart. Both use
the thresholds of the inventory: CPU warning 80% and critical 95%, memory
warning 80% and critical 90%.

The checks are implemented in Git but not deployed yet. The HOST-RESOURCES-MIB
objects have not been confirmed on `gw1.academy` yet, because the device is
not reachable from the workstation that prepared the change. Confirm them
from the monitoring VM before the deployment:

```sh
snmpwalk -v2c -c <community> 10.5.5.1 1.3.6.1.2.1.25.3.3.1.2
snmpwalk -v2c -c <community> 10.5.5.1 1.3.6.1.2.1.25.2.3.1
```

The services are rendered only for a MikroTik device with
`resource_checks: true` in the inventory. Today only `gw1.academy` carries the
flag; the WiFi controllers and the access points keep the host and uptime
checks only.

## The commands

The check commands are defined in `bootstrap/nagios/commands.cfg`. The SNMP
commands read the community from the `$USER2$` macro, which the startup
playbook writes into the runtime resource file from the Docker secret. The
`check_nwc_health` based commands resolve the interfaces by name and keep
their rate state in `/omd/sites/demo/var/check_nwc_health`.

`check_snmp_sysuptime_cmr621` takes the critical threshold as `$ARG1$` in
TimeTicks and appends the colon of the Nagios range, so the rendered value is
`-c 60000:`. The template computes `$ARG1$` from
`thresholds.uptime.critical_seconds`.

## The contact

Every host and every service carries the contact `omdadmin`, the same name
as the Thruk user, defined in `bootstrap/nagios/contacts.cfg`. Its
notifications are disabled, so nothing is sent out yet; the file carries two
no-op notification commands and an always-on period because Naemon requires
them for every contact, see [troubleshooting.md](troubleshooting.md). When
the Telegram notifications are implemented, the no-op commands are replaced.

## What is intentionally absent

- The MikroTik WiFi controllers and access points receive no CPU and memory
  checks, because their HOST-RESOURCES-MIB objects are not confirmed yet and
  the inventory does not set `resource_checks` for them.
- PoE checks are absent, the switches expose no POWER-ETHERNET-MIB objects.
- Port security checks are absent, port security is not confirmed on the
  switches.
- Hardware, temperature and power supply checks are absent on `rtr1.academy`
  and the MikroTik devices, they are planned in
  [planned-checks.md](planned-checks.md). The Cisco switches receive the
  hardware health check.
- Cameras are outside the SNMP scope; once they are enabled and addressed,
  they receive the ICMP host check only, with no SNMP, RTSP or ONVIF checks.
- Monitoring alerts to Telegram are deferred, the pipeline notifications are
  a separate concern.

## Default route and next hop reachability

Implemented in this change, pending validation and deployment approval.
The service is rendered only for the enabled Cisco router `rtr1.academy`.
The plugin queries the standard IPv4 `ipRouteTable` over SNMPv2c and uses
ICMP from the monitoring container to the returned next hop. It returns OK
(0) for a valid route and responding hop, CRITICAL (2) for a missing or
invalid default route in a readable table or a nonresponding hop, and
UNKNOWN (3) for unreadable/incomplete data or execution errors.

The runtime-only community file is installed by Ansible from the existing
Docker secret with mode 0600. The plugin supplies the community through a
private temporary Net-SNMP configuration file, not process arguments.

The proposed schedule is a five-minute normal interval and four attempts
one minute apart (approximately three minutes from first failure to HARD
CRITICAL). Confirm and calibrate the retry policy before deployment.
The standard legacy table may not represent multiple next hops or be exposed
by the device; an empty or unsupported table is UNKNOWN. ICMP reachability
from the monitoring container does not prove Internet connectivity from the
router. Confirm table support, route type and ICMP reachability from the
monitoring container before approving merge or deployment.

Offline tests (no network or real credentials):
`python3 -m unittest discover -s tests -p test_default_route.py -v`.
Full OMD/Naemon validation and live device validation remain required.
