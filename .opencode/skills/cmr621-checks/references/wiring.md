# Wiring a check into the repository

A check reaches the core through three files. The order below is the order
that keeps every step verifiable.

## 1. The command, `bootstrap/nagios/commands.cfg`

The command definition names the plugin and its arguments. The SNMP
commands read the community from the `$USER2$` macro, which the startup
playbook writes into the runtime resource file from the Docker secret. Never
put the community into the command line.

```
define command {
    command_name check_nwc_cpu_cmr621
    command_line $USER1$/check_nwc_health --hostname="$HOSTADDRESS$" --community="$USER2$" --protocol=2c --mode=cpu-load --warning=$ARG1$ --critical=$ARG2$
}
```

The interface modes resolve the interface by name through `--name`, never
by a hardcoded ifIndex. The rate based modes keep their state in
`/omd/sites/demo/var/check_nwc_health`.

## 2. The service, `bootstrap/templates/devices.cfg.j2`

The service is rendered inside the vendor and device class branch. The Cisco
specific branch is `vendor == 'cisco'`. The MikroTik CPU and memory services
are rendered for `vendor == 'mikrotik'` only when the device carries
`resource_checks: true`, so a device is enabled for them deliberately. Every
host and every service carries
`contacts {{ monitoring_inventory.admin_contact }}`, the contact has to be
assigned or the groups stay hidden in the web interface.

The thresholds come from the inventory, never as literals in the template:

```
{% set cpu = monitoring_inventory.thresholds.cpu %}
check_command check_nwc_cpu_cmr621!{{ cpu.warning_percent }}!{{ cpu.critical_percent }}
```

## 3. The thresholds and the device set, `bootstrap/inventory/devices.yml`

The thresholds live under `thresholds`, next to the existing CPU and memory
entries. A device that receives the check needs its `enabled` flag set, and
its address has to be approved for monitoring, its reachability from the
monitoring VM confirmed.

## The SNMP objects per vendor

Confirm the objects on the device before fixing the thresholds.

For the Cisco devices:

```sh
snmpwalk -v2c -c <community> <address> 1.3.6.1.2.1.1        # SNMPv2-MIB
snmpwalk -v2c -c <community> <address> 1.3.6.1.2.1.2.2.1    # IF-MIB
snmpwalk -v2c -c <community> <address> 1.3.6.1.4.1.9.9.13    # CISCO-ENVMON-MIB
snmpwalk -v2c -c <community> <address> 1.3.6.1.4.1.9.9.109   # CISCO-PROCESS-MIB
```

For the MikroTik devices, the root of the MIKROTIK-MIB and the standard
HOST-RESOURCES-MIB:

```sh
snmpwalk -v2c -c <community> <address> 1.3.6.1.4.1.14988      # MIKROTIK-MIB
snmpwalk -v2c -c <community> <address> 1.3.6.1.2.1.25.3.3.1.2 # hrProcessorLoad
snmpwalk -v2c -c <community> <address> 1.3.6.1.2.1.25.2.3.1   # hrStorageTable, the RAM row
```

RouterOS does not publish the CPU load and the memory usage in MIKROTIK-MIB.
The CPU and memory checks of gw1.academy use HOST-RESOURCES-MIB through
`check_nwc_health --servertype=generic_hostresources`. The exact leaf objects
of the other checks are read from the device, they are not guessed. The
planned checks and their open prerequisites are in
`../../../docs/planned-checks.md`.

## What happens after the change

The startup playbook removes the project configuration files of previous
deployments, installs the current ones, renders the devices and regenerates
the precache with `naemon -pv`, which verifies the configuration. The
pipeline repeats the whole playbook in a scratch container before the
production deployment and compares the state of the core with the inventory
after it.
