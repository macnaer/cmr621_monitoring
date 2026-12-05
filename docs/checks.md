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
| Interface status | `check_nwc_interface_status_cmr621` | the interfaces of the inventory | expected up |
| Interface utilization | `check_nwc_interface_usage_cmr621` | the interfaces of the inventory | warning 80%, critical 90% of the link speed |
| Interface errors | `check_nwc_interface_errors_cmr621` | the interfaces of the inventory | the plugin defaults, calibrated later |
| Interface discards | `check_nwc_interface_discards_cmr621` | the interfaces of the inventory | the plugin defaults, calibrated later |

Every network device with an address is enabled. The CPU and memory checks
run on the Cisco devices only, the MikroTik devices receive the host alive
and the SNMP agent and uptime checks until their MIB objects are confirmed.
The cameras stay disabled, they have no address yet. The interfaces in scope
are `GigabitEthernet0/0/0` and `GigabitEthernet0/0/1` of `rtr1.academy`,
resolved by name through the plugin, never by a hardcoded ifIndex.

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
- Hardware, temperature and power supply checks are absent for the same
  reason, they are planned in [planned-checks.md](planned-checks.md).
- Cameras receive ICMP only, no SNMP, RTSP or ONVIF checks.
- Monitoring alerts to Telegram are deferred, the pipeline notifications are
  a separate concern.
