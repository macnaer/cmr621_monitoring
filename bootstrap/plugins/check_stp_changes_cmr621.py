#!/usr/bin/env python3
"""Spanning tree topology change rate per VLAN on Cisco PVST+ switches.

Usage:
    check_stp_changes_cmr621.py -H <address> -C <community>
        [--warning 6] [--sustained 3] [--window 3600]
        [--state-dir /omd/sites/demo/var/check_stp_cmr621]

The plugin reads the operational VLANs from CISCO-VTP-MIB (vtpVlanState) and,
for every VLAN, the BRIDGE-MIB counter dot1dStpTopChanges through the Cisco
community indexing "<community>@<vlan>". It keeps the samples of the last
window in a state file and counts the topology changes per VLAN inside the
window.

    OK        no VLAN exceeds the warning number of changes in the window
    WARNING   a VLAN exceeds it
    CRITICAL  a VLAN exceeds it and new changes kept arriving in
              <sustained> consecutive checks, the instability is ongoing
    UNKNOWN   the switch, the MIB or the state file cannot be read

The first check of a VLAN only records a baseline. A counter that went down,
after a restart of the switch, resets the baseline of the VLAN. A VLAN that
did not answer keeps its previous samples, a single lost SNMP packet does not
reset the window. All requests share one deadline that stays below the
service check timeout of the core.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
STATE_NAMES = {OK: "OK", WARNING: "WARNING", CRITICAL: "CRITICAL", UNKNOWN: "UNKNOWN"}

VTP_VLAN_STATE = ".1.3.6.1.4.1.9.9.46.1.3.1.1.2.1"
STP_TOP_CHANGES = ".1.3.6.1.2.1.17.2.4.0"
VLAN_OPERATIONAL = "1"
# VLANs 1002-1005 are the reserved FDDI and Token Ring VLANs, they run no STP
RESERVED_VLANS = range(1002, 1006)

# Whitelists for the values that reach the command line and the file system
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
        message = (result.stderr or result.stdout).strip().splitlines()
        raise PluginError("SNMP request failed: {0}".format(message[0] if message else "no output"))
    return result.stdout


def operational_vlans(address, community, timeout):
    """Return the sorted list of operational VLAN ids from CISCO-VTP-MIB."""
    output = run_snmp(
        [snmp_tool("snmpwalk"), "-v2c", "-c", community, "-On", "-Oq", "-Oe", "-t", "2", "-r", "1",
         address, VTP_VLAN_STATE],
        timeout,
    )
    vlans = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) != 2 or not parts[0].startswith(VTP_VLAN_STATE + "."):
            continue
        vlan_text = parts[0][len(VTP_VLAN_STATE) + 1:]
        if not vlan_text.isdigit():
            continue
        vlan = int(vlan_text)
        if parts[1] == VLAN_OPERATIONAL and vlan not in RESERVED_VLANS:
            vlans.append(vlan)
    if not vlans:
        raise PluginError("CISCO-VTP-MIB returned no operational VLAN")
    return sorted(vlans)


def topology_changes(address, community, vlan, timeout):
    """Return dot1dStpTopChanges of one VLAN, or None when it has no STP instance."""
    try:
        output = run_snmp(
            [snmp_tool("snmpget"), "-v2c", "-c", "{0}@{1}".format(community, vlan),
             "-On", "-Oqv", "-t", "1", "-r", "1", address, STP_TOP_CHANGES],
            timeout,
        )
    except PluginError:
        return None
    value = output.strip()
    # "No Such Instance" or "No Such Object": the VLAN has no STP instance
    return int(value) if value.isdigit() else None


def load_state(path):
    """Read the state file, an absent or broken file starts from scratch."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        return {"vlans": {}}
    if not isinstance(state, dict) or not isinstance(state.get("vlans"), dict):
        return {"vlans": {}}
    return state


def save_state(path, state):
    """Write the state file atomically so a parallel reader never sees half a file."""
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o750, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=directory, prefix=".stp-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(state, stream)
        os.replace(temporary, path)
    except OSError:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def evaluate(previous, count, now, window, warning, sustained):
    """Update the state of one VLAN and return (state, changes, new_entry)."""
    samples = previous.get("samples", []) if isinstance(previous, dict) else []
    over = previous.get("over", 0) if isinstance(previous, dict) else 0
    samples = [s for s in samples if isinstance(s, list) and len(s) == 2]

    if not samples or count < samples[-1][1]:
        # First sample or a counter reset after a restart: baseline only
        return OK, None, {"samples": [[now, count]], "over": 0}

    new_changes = count > samples[-1][1]
    samples.append([now, count])
    # Keep the samples of the window plus the newest one older than it, so the
    # change count always covers the whole window
    inside = [s for s in samples if now - s[0] <= window]
    older = [s for s in samples if now - s[0] > window]
    if older:
        inside.insert(0, older[-1])
    changes = count - inside[0][1]

    # "over" counts the consecutive checks with new changes while the window
    # is above the threshold. A burst that stopped keeps the warning until it
    # leaves the window, but it never turns critical on its own.
    if changes > warning and new_changes:
        over += 1
    else:
        over = 0
    if changes > warning and over >= sustained:
        state = CRITICAL
    elif changes > warning:
        state = WARNING
    else:
        state = OK
    return state, changes, {"samples": inside, "over": over}


def main():
    parser = PluginArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-H", "--hostname", required=True)
    parser.add_argument("-C", "--community", required=True)
    parser.add_argument("--warning", type=int, default=6,
                        help="changes per VLAN in the window above which the check warns")
    parser.add_argument("--sustained", type=int, default=3,
                        help="consecutive warning checks that turn into critical")
    parser.add_argument("--window", type=int, default=3600, help="window in seconds")
    parser.add_argument("--state-dir", default="/omd/sites/demo/var/check_stp_cmr621")
    parser.add_argument("--timeout", type=int, default=10, help="timeout of one SNMP request")
    parser.add_argument("--deadline", type=int, default=40,
                        help="seconds for the whole check, below the service check timeout")
    args = parser.parse_args()

    if not ADDRESS_RE.match(args.hostname):
        raise PluginError("invalid host address")
    if not COMMUNITY_RE.match(args.community):
        raise PluginError("invalid SNMP community characters")
    if args.warning < 0 or args.sustained < 1 or args.window < 60:
        raise PluginError("invalid thresholds")

    # The address passed the whitelist, so it is a safe file name
    state_path = os.path.join(args.state_dir, args.hostname.replace(":", "_") + ".json")
    state = load_state(state_path)
    now = int(time.time())
    deadline = time.monotonic() + args.deadline

    vlans = operational_vlans(args.hostname, args.community, args.timeout)
    results = []
    new_vlans = {}
    not_polled = 0
    no_answer = 0
    for vlan in vlans:
        previous = state["vlans"].get(str(vlan))
        count = None
        if time.monotonic() < deadline:
            count = topology_changes(args.hostname, args.community, vlan, args.timeout)
        else:
            not_polled += 1
        if count is None:
            if time.monotonic() < deadline:
                no_answer += 1
            # No answer or no time left: keep the previous samples of the VLAN
            if previous is not None:
                new_vlans[str(vlan)] = previous
            continue
        status, changes, entry = evaluate(
            previous or {}, count, now, args.window, args.warning, args.sustained
        )
        new_vlans[str(vlan)] = entry
        results.append((vlan, status, changes, count))

    if not results:
        # Nothing was measured, the state file stays as it is
        raise PluginError("no VLAN returned dot1dStpTopChanges")
    # Only the VLANs that are no longer operational are dropped from the state
    save_state(state_path, {"vlans": new_vlans})

    worst = max(status for _, status, _, _ in results)
    window_minutes = args.window // 60
    problems = [
        "VLAN {0}: {1} changes in {2} min".format(vlan, changes, window_minutes)
        for vlan, status, changes, _ in results if status != OK
    ]
    measured = [r for r in results if r[2] is not None]
    if problems:
        summary = ", ".join(problems)
    elif measured:
        top = max(measured, key=lambda r: r[2])
        summary = "{0} VLANs, at most {1} changes in {2} min (VLAN {3})".format(
            len(results), top[2], window_minutes, top[0])
    else:
        summary = "{0} VLANs, baseline initialized".format(len(results))
    # Notes do not change the state: a VLAN without active ports has no STP
    # instance, and a deadline hit is visible without hiding the result
    if no_answer:
        summary += ", {0} VLANs without STP instance or answer".format(no_answer)
    if not_polled:
        summary += ", {0} VLANs not polled before the deadline".format(not_polled)

    details = []
    perfdata = []
    for vlan, status, changes, count in results:
        shown = "baseline" if changes is None else "{0} changes".format(changes)
        details.append("VLAN {0}: {1}, total {2}".format(vlan, shown, count))
        if changes is not None:
            perfdata.append("vlan{0}_changes={1};{2}".format(vlan, changes, args.warning))
        perfdata.append("vlan{0}_total={1}c".format(vlan, count))

    print("{0} - {1}|{2}".format(STATE_NAMES[worst], summary, " ".join(perfdata)))
    print("\n".join(details))
    return worst


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PluginError as error:
        print("UNKNOWN - {0}".format(error))
        sys.exit(UNKNOWN)
    except Exception as error:  # noqa: BLE001 - a plugin must never crash without a state
        print("UNKNOWN - unexpected error: {0}".format(type(error).__name__))
        sys.exit(UNKNOWN)
