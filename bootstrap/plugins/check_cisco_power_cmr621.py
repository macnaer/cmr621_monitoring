#!/usr/bin/env python3
"""Power supply state of a Cisco device through ENTITY-MIB and FRU control.

Usage:
    check_cisco_power_cmr621.py -H <address> -C <community>
        [--timeout 5] [--deadline 30]

The plugin walks entPhysicalClass, entPhysicalName and entPhysicalDescr from
ENTITY-MIB and cefcFRUOperState from CISCO-ENTITY-FRU-CONTROL-MIB. Only the
entities of class powerSupply(6) that carry a cefcFRUOperState row are counted
as power supplies. A chassis can expose a logical "Power Supply" entity without
a FRU state row, it is not a second physical supply and is ignored.

    OK        every counted power supply is on; a single supply carries the
              note that redundancy is not available
    WARNING   a counted supply is not present while another one is on, the
              device runs without redundancy
    CRITICAL  a supply is off or not functioning
    UNKNOWN   the state is unknown, no supply is present or no FRU-controlled
              power supply was found

The check is stateless. All SNMP requests share one deadline that stays below
the service check timeout of the core.
"""

import argparse
import re
import shutil
import subprocess
import sys
import time
from collections import Counter

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
STATE_NAMES = {OK: "OK", WARNING: "WARNING", CRITICAL: "CRITICAL", UNKNOWN: "UNKNOWN"}

ENTITY_CLASS = ".1.3.6.1.2.1.47.1.1.1.1.5"
ENTITY_DESCR = ".1.3.6.1.2.1.47.1.1.1.1.2"
ENTITY_NAME = ".1.3.6.1.2.1.47.1.1.1.1.7"
FRU_OPER_STATE = ".1.3.6.1.4.1.9.9.117.1.1.2.1.2"

POWER_SUPPLY = 6
STATE_UNKNOWN = 1
STATE_ON = 2
STATE_OFF = 3
STATE_NOT_PRESENT = 4
STATE_NOT_FUNCTIONING = 5

# Whitelists for the values that reach the command line
# The first character is never "-", so the address cannot become an option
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
        lines = (result.stderr or result.stdout).strip().splitlines()
        message = lines[0] if lines else "no output"
        for position, argument in enumerate(argv[:-1]):
            if argument == "-c":
                message = message.replace(argv[position + 1], "***")
        raise PluginError("SNMP request failed: {0}".format(message))
    return result.stdout


def request_timeout(timeout, deadline):
    """Return the timeout of one request, bounded by the deadline of the check."""
    left = deadline - time.monotonic()
    if left < 1:
        raise PluginError("the check deadline expired before the SNMP request")
    return min(timeout, left)


def parse_walk(output, base_oid):
    """Return the column as a dict of entity index to the raw value."""
    values = {}
    prefix = base_oid + "."
    for line in output.splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        oid, value = parts
        if not oid.startswith(prefix):
            continue
        index = oid[len(prefix):]
        if not index.isdigit():
            continue
        value = value.strip()
        # -Oq prints "OID value", without the "= " of the default format
        if value.startswith("= "):
            value = value[2:]
        values[int(index)] = value
    return values


def clean_string(value):
    """Drop the surrounding quotes that snmpwalk puts around string values."""
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def parse_integer(value):
    """Return an integer column value, or None when the value is not numeric."""
    text = value.strip()
    if text.startswith("INTEGER:"):
        text = text.split(":", 1)[1].strip()
    if not text.lstrip("-").isdigit():
        return None
    return int(text)


def walk_column(address, community, oid, timeout):
    """Walk one OID and return its raw values by entity index."""
    output = run_snmp(
        [snmp_tool("snmpwalk"), "-v2c", "-c", community, "-On", "-Oq", "-Oe",
         "-t", "2", "-r", "1", address, oid],
        timeout,
    )
    return parse_walk(output, oid)


def integer_column(address, community, oid, timeout):
    """Walk one integer column and skip the rows with a non numeric value."""
    values = {}
    for index, raw in walk_column(address, community, oid, timeout).items():
        value = parse_integer(raw)
        if value is not None:
            values[index] = value
    return values


def string_column(address, community, oid, timeout):
    """Walk one string column and remove the snmpwalk quoting."""
    return {
        index: clean_string(raw)
        for index, raw in walk_column(address, community, oid, timeout).items()
    }


def read_power_supplies(address, community, timeout, deadline):
    """Return the FRU-controlled power supplies with their operational state."""
    classes = integer_column(
        address, community, ENTITY_CLASS, request_timeout(timeout, deadline))
    names = string_column(
        address, community, ENTITY_NAME, request_timeout(timeout, deadline))
    descriptions = string_column(
        address, community, ENTITY_DESCR, request_timeout(timeout, deadline))
    states = integer_column(
        address, community, FRU_OPER_STATE, request_timeout(timeout, deadline))

    supplies = []
    for index in sorted(classes):
        if classes[index] != POWER_SUPPLY:
            continue
        # A powerSupply entity without a FRU state row is a logical object,
        # not a physical supply. Counting it would invent a second supply.
        if index not in states:
            continue
        name = names.get(index) or descriptions.get(index) or "entity {0}".format(index)
        supplies.append({
            "index": index,
            "name": name,
            "description": descriptions.get(index, ""),
            "state": states[index],
        })
    return supplies


def state_name(state):
    """Return the CISCO-ENTITY-FRU-CONTROL-MIB name of an operational state."""
    return {
        STATE_UNKNOWN: "unknown",
        STATE_ON: "on",
        STATE_OFF: "off",
        STATE_NOT_PRESENT: "not present",
        STATE_NOT_FUNCTIONING: "not functioning",
    }.get(state, "unexpected ({0})".format(state))


def count_states(supplies):
    """Count the supplies per operational state."""
    counts = Counter()
    counts["total"] = len(supplies)
    for supply in supplies:
        state = supply["state"]
        if state == STATE_ON:
            counts["on"] += 1
        elif state == STATE_OFF:
            counts["off"] += 1
        elif state == STATE_NOT_PRESENT:
            counts["not_present"] += 1
        elif state == STATE_NOT_FUNCTIONING:
            counts["not_functioning"] += 1
        else:
            counts["unknown"] += 1
    return counts


def evaluate(supplies):
    """Return the overall state and the counters of the supplies."""
    counts = count_states(supplies)
    if counts["total"] == 0:
        return UNKNOWN, counts
    if counts["off"] or counts["not_functioning"]:
        return CRITICAL, counts
    if counts["unknown"]:
        return UNKNOWN, counts
    if counts["not_present"]:
        if counts["on"] == 0:
            return UNKNOWN, counts
        return WARNING, counts
    return OK, counts


def plural(count, singular, multiple):
    """Return a counted noun with the matching singular or plural form."""
    return "{0} {1}".format(count, singular if count == 1 else multiple)


def summarize(supplies, state, counts):
    """Return the one line summary of the check result."""
    names = ", ".join(supply["name"] for supply in supplies)
    if state == OK:
        if counts["total"] == 1:
            return "1 power supply on ({0}); single PSU, redundancy not available".format(names)
        return "{0} on ({1})".format(
            plural(counts["total"], "power supply", "power supplies"), names)
    if state == WARNING:
        return "{0} on, {1} not present ({2}); redundancy not available".format(
            plural(counts["on"], "power supply", "power supplies"),
            counts["not_present"], names)
    if state == CRITICAL:
        problems = [
            "{0} {1}".format(supply["name"], state_name(supply["state"]))
            for supply in supplies
            if supply["state"] in (STATE_OFF, STATE_NOT_FUNCTIONING)
        ]
        return ", ".join(problems)
    if counts["total"] == 0:
        return "no FRU-controlled power supply found"
    if counts["not_present"] == counts["total"]:
        return "no power supply present"
    problems = [
        "{0} {1}".format(supply["name"], state_name(supply["state"]))
        for supply in supplies
        if supply["state"] != STATE_ON
    ]
    return ", ".join(problems) if problems else "power supply state unknown"


def performance_data(counts):
    """Return the performance data of the counters."""
    return "psu_total={0} psu_on={1} psu_off={2}".format(
        counts["total"], counts["on"], counts["off"])


def details(supplies):
    """Return one detail line per counted supply."""
    lines = []
    for supply in supplies:
        line = "{0} (entity {1}): {2}".format(
            supply["name"], supply["index"], state_name(supply["state"]))
        if supply["description"] and supply["description"] != supply["name"]:
            line += ", {0}".format(supply["description"])
        lines.append(line)
    return lines


def main():
    parser = PluginArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-H", "--hostname", required=True)
    parser.add_argument("-C", "--community", required=True)
    parser.add_argument("--timeout", type=int, default=5, help="timeout of one SNMP request")
    parser.add_argument("--deadline", type=int, default=30,
                        help="seconds for the whole check, below the service check timeout")
    args = parser.parse_args()

    if not ADDRESS_RE.match(args.hostname):
        raise PluginError("invalid host address")
    if not COMMUNITY_RE.match(args.community):
        raise PluginError("invalid SNMP community characters")
    if args.timeout < 1 or args.deadline < 1:
        raise PluginError("invalid timeout or deadline")

    deadline = time.monotonic() + args.deadline
    supplies = read_power_supplies(
        args.hostname, args.community, args.timeout, deadline)
    state, counts = evaluate(supplies)
    summary = summarize(supplies, state, counts)

    print("{0} - {1} | {2}".format(STATE_NAMES[state], summary, performance_data(counts)))
    for line in details(supplies):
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
