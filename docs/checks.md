# Deployed checks

The reference of the checks that are deployed today. The checks that are
planned but not implemented yet are in [planned-checks.md](planned-checks.md).

## The check set

Every enabled device receives the host alive check, an ICMP check through
the `generic-host` template. Every enabled network device additionally
receives the SNMP agent and uptime check, which also proves that the SNMP
agent of the device answers with the configured community.

| Check | Command | Device class | Thresholds |
| --- | --- | --- | --- |
| Host alive | `check-host-alive` | every enabled device | 3 attempts |
| SNMP agent and uptime | `check_snmp_sysuptime_cmr621` | enabled network devices | 3 attempts |
| CPU load | `check_nwc_cpu_cmr621` | enabled Cisco devices | warning 80%, critical 95% |
| Memory usage | `check_nwc_memory_cmr621` | enabled Cisco devices | warning 80%, critical 90% |
| Hardware health | `check_nwc_hardware_health_cmr621` | enabled Cisco switches | the thresholds of the vendor, read by the plugin |
| STP topology changes | `check_stp_changes_cmr621` | enabled Cisco switches | per VLAN: warning above 6 changes in 60 min, critical when new changes keep arriving in 3 checks in a row |
| Interface status | `check_nwc_interface_status_cmr621` | the interfaces of the inventory | expected up |
| Interface utilization | `check_nwc_interface_usage_cmr621` | the interfaces of the inventory | warning 80%, critical 90% of the link speed |
| Interface errors | `check_nwc_interface_errors_cmr621` | the interfaces of the inventory | the plugin defaults, calibrated later |
| Interface discards | `check_nwc_interface_discards_cmr621` | the interfaces of the inventory | the plugin defaults, calibrated later |

Every network device with an address is enabled. The CPU and memory checks
run on the Cisco devices only, the MikroTik devices receive the host alive
and the SNMP agent and uptime checks until their MIB objects are confirmed.
The cameras stay disabled, they have no address yet. The interfaces in scope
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

The CPU check uses five one-minute attempts, so that a brief spike does not
raise an alert. The errors and discards checks are rate based, they compare
counters over the check interval; their thresholds stay at the plugin
defaults until a baseline has been observed.

## The commands

The check commands are defined in `bootstrap/nagios/commands.cfg`. The SNMP
commands read the community from the `$USER2$` macro, which the startup
playbook writes into the runtime resource file from the Docker secret. The
`check_nwc_health` based commands resolve the interfaces by name and keep
their rate state in `/omd/sites/demo/var/check_nwc_health`.

## The contact

Every host and every service carries the contact `omdadmin`, the same name
as the Thruk user, defined in `bootstrap/nagios/contacts.cfg`. Its
notifications are disabled, so nothing is sent out yet; the file carries two
no-op notification commands and an always-on period because Naemon requires
them for every contact, see [troubleshooting.md](troubleshooting.md). When
the Telegram notifications are implemented, the no-op commands are replaced.

## What is intentionally absent

- MikroTik devices receive no CPU and memory checks, because the RouterOS
  MIB objects have to be confirmed on the devices first.
- PoE checks are absent, the switches expose no POWER-ETHERNET-MIB objects.
- Port security checks are absent, port security is not confirmed on the
  switches.
- Hardware, temperature and power supply checks are absent on the router and
  the MikroTik devices, they are planned in
  [planned-checks.md](planned-checks.md). The Cisco switches receive the
  hardware health check.
- Cameras receive ICMP only, no SNMP, RTSP or ONVIF checks.
- Monitoring alerts to Telegram are deferred, the pipeline notifications are
  a separate concern.
