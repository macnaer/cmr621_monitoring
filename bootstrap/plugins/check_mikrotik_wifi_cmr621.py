#!/usr/bin/env python3
"""Wireless state of MikroTik CAPsMAN controllers and access points.

Usage:
    check_mikrotik_wifi_cmr621.py -H <address> -C <community>
        --mode caps --expected 4
    check_mikrotik_wifi_cmr621.py -H <address> -C <community>
        --mode clients --min-clients 1

The plugin reads the wireless objects of MIKROTIK-MIB
(`1.3.6.1.4.1.14988`) over SNMPv2c:

    caps     on a controller, `mtxrWlCMRemoteTable`
             (`.1.3.6.1.4.1.14988.1.1.1.11`): the CAPs registered at the
             controller, their name and state. CRITICAL when the table
             holds fewer rows than the number the inventory expects.
    clients  on an access point, `mtxrWlRtabEntryCount`
             (`.1.3.6.1.4.1.14988.1.1.1.4`): the number of associated
             clients. WARNING when it stays below the minimum. On CAPsMAN
             the clients may live in the table of the controller instead of
             the local registration table of the CAP, so the minimum is 0
             by default and the service stays informational until the live
             survey shows where the clients are counted.

    OK        the count satisfies the threshold
    WARNING   the client count stays below the minimum
    CRITICAL  the registered CAP count stays below the expected number
    UNKNOWN   the device, the community or the MIB objects cannot be
              read. The wireless tables of MIKROTIK-MIB are populated
              only by the firmwares that implement them, so a missing
              object ends the check with UNKNOWN instead of a false OK.

The state column of a registered CAP is reported verbatim: in the current
revision of MIKROTIK-MIB `mtxrWlCMRemoteState` is a string, older revisions
carry a number, so the value is printed as it arrives and a decoding can be
added once the live survey shows what the devices return.
"""

import argparse
import re
import shutil
import subprocess
import sys

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
STATE_NAMES = {OK: "OK", WARNING: "WARNING", CRITICAL: "CRITICAL", UNKNOWN: "UNKNOWN"}

CAPS_REMOTE_TABLE = ".1.3.6.1.4.1.14988.1.1.1.11"
CAPS_REMOTE_COUNT = ".1.3.6.1.4.1.14988.1.1.1.10"
RTAB_ENTRY_COUNT = ".1.3.6.1.4.1.14988.1.1.1.4"

# Columns of mtxrWlCMRemoteTable. The entry OID is table.1 and every
# instance appends the column first and the row index last:
# table.1.<column>.<row-index>, the SNMP order of a columnar table.
CAP_NAME_COLUMN = 2
CAP_STATE_COLUMN = 3
CAP_ADDRESS_COLUMN = 4

# Whitelists for the values that reach the command line, the first
# character is never "-", so the address cannot become an option
ADDRESS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.:-]{0,252}$")
COMMUNITY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class PluginError(Exception):
    """An error that ends the check with UNKNOWN."""


class PluginArgumentParser(argparse.ArgumentParser):
    """An argument error ends with UNKNOWN instead of the argparse exit code 2."""

    def error(self, message):
        raise PluginError("invalid arguments: {0}".format(message))


def snmp_tool(name):
    """Return the absolute path of a net-snmp tool or fail."""
    path = shutil.which(name)
    if not path:
        raise PluginError("{0} is not installed on the monitoring server".format(name))
    return path


def run_snmp(argv, timeout):
    """Run a net-snmp tool without a shell and return its standard output."""
    try:
        result = subprocess.run(
            argv, shell=False, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        raise PluginError("SNMP request timed out")
    if result.returncode != 0:
        # The community is part of argv, never echo argv into the output
        message = (result.stderr or result.stdout).strip().splitlines()
        raise PluginError("SNMP request failed: {0}".format(message[0] if message else "no output"))
    return result.stdout


def read_int_oid(address, community, oid, timeout):
    """Return the numeric value of one OID, or None when it has none."""
    try:
        output = run_snmp(
            [snmp_tool("snmpget"), "-v2c", "-c", community,
             "-On", "-Oqv", "-t", "2", "-r", "1", address, oid],
            timeout,
        )
    except PluginError:
        return None
    value = output.strip()
    return int(value) if value.isdigit() else None


def registered_caps(address, community, timeout):
    """Return the CAPs of mtxrWlCMRemoteTable as (row, name, state, address)."""
    output = run_snmp(
        [snmp_tool("snmpwalk"), "-v2c", "-c", community,
         "-On", "-Oq", "-t", "2", "-r", "1", address, CAPS_REMOTE_TABLE],
        timeout,
    )
    rows = {}
    prefix = CAPS_REMOTE_TABLE + ".1."
    for line in output.splitlines():
        # snmpwalk -Oq prints "OID value" separated by a single space,
        # there is no " = " separator in this format
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        oid, value = parts
        if not oid.startswith(prefix):
            continue
        rest = oid[len(prefix):].split(".")
        if len(rest) != 2 or not all(part.isdigit() for part in rest):
            continue
        column, row = int(rest[0]), int(rest[1])
        rows.setdefault(row, {})[column] = value.strip().strip('"')
    caps = []
    for row in sorted(rows):
        columns = rows[row]
        caps.append((
            row,
            columns.get(CAP_NAME_COLUMN, "?"),
            columns.get(CAP_STATE_COLUMN, "?"),
            columns.get(CAP_ADDRESS_COLUMN, "?"),
        ))
    return caps


def main():
    parser = PluginArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-H", "--hostname", required=True)
    parser.add_argument("-C", "--community", required=True)
    parser.add_argument("--mode", required=True, choices=["caps", "clients"],
                        help="caps on a controller, clients on an access point")
    parser.add_argument("--expected", type=int, default=0,
                        help="CAPs the inventory assigns to the controller")
    parser.add_argument("--min-clients", type=int, default=0,
                        help="clients the access point is expected to serve")
    parser.add_argument("--timeout", type=int, default=10, help="timeout of one SNMP request")
    args = parser.parse_args()

    if not ADDRESS_RE.match(args.hostname):
        raise PluginError("invalid host address")
    if not COMMUNITY_RE.match(args.community):
        raise PluginError("invalid SNMP community characters")
    if args.expected < 0 or args.min_clients < 0:
        raise PluginError("invalid thresholds")

    if args.mode == "caps":
        try:
            caps = registered_caps(args.hostname, args.community, args.timeout)
        except PluginError:
            # A firmware that does not populate the table fails the walk
            # altogether; the entry count scalar below is the last resort
            # before UNKNOWN.
            caps = []
        count = len(caps)
        if count == 0:
            # The table walk is empty: fall back to the entry count scalar
            # so a firmware that populates the scalar but not the table
            # still reports a number.
            scalar = read_int_oid(args.hostname, args.community,
                                  CAPS_REMOTE_COUNT, args.timeout)
            if scalar is None:
                raise PluginError(
                    "MIKROTIK-MIB CAPsMAN table is empty or not populated "
                    "by this firmware"
                )
            count = scalar
        if count < args.expected:
            state = CRITICAL
        else:
            state = OK
        summary = "{0} CAPs registered, expected {1}".format(count, args.expected)
        perfdata = "caps={0};{1}".format(count, args.expected)
        details = [
            "CAP {0}: state {1}, address {2}".format(name, cap_state, cap_address)
            for _, name, cap_state, cap_address in caps
        ]
        if details and count != len(caps):
            details.append("entry count scalar {0}, table rows {1}".format(count, len(caps)))
    else:
        count = read_int_oid(args.hostname, args.community, RTAB_ENTRY_COUNT, args.timeout)
        if count is None:
            raise PluginError(
                "MIKROTIK-MIB mtxrWlRtabEntryCount is not populated "
                "by this firmware"
            )
        state = WARNING if count < args.min_clients else OK
        summary = "{0} associated clients, minimum {1}".format(count, args.min_clients)
        perfdata = "clients={0};{1}".format(count, args.min_clients)
        details = []

    print("{0} - {1}|{2}".format(STATE_NAMES[state], summary, perfdata))
    for line in details:
        print(line)
    return state


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PluginError as error:
        print("UNKNOWN - {0}".format(error))
        sys.exit(UNKNOWN)
    except Exception as error:  # noqa: BLE001 - a plugin must never crash without a state
        print("UNKNOWN - unexpected error: {0}".format(type(error).__name__))
        sys.exit(UNKNOWN)