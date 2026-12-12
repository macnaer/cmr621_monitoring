#!/usr/bin/env python3
"""Report utilization for an explicit set of DHCP pools from a JSON snapshot."""

import argparse
import re
import sys

from dhcp_pool_source import SnapshotError, load_snapshot


OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
LABELS = ("OK", "WARNING", "CRITICAL", "UNKNOWN")
POOL_NAME = re.compile(r"[A-Za-z0-9_.-]{1,80}")
# A confirmed critical result remains visible even when other data is unavailable.
STATE_PRIORITY = {OK: 0, WARNING: 1, UNKNOWN: 2, CRITICAL: 3}


class PluginError(Exception):
    """The check parameters are invalid."""


class PluginArgumentParser(argparse.ArgumentParser):
    def error(self, _message):
        raise PluginError(
            "Invalid arguments (use --help for required options)"
        )


def valid_name(name):
    return isinstance(name, str) and POOL_NAME.fullmatch(name) is not None


def validate_settings(expected_pools, warning, critical):
    if not (
        type(warning) is int and type(critical) is int
        and 1 <= warning < critical <= 100
    ):
        raise PluginError("Thresholds must satisfy 1 <= warning < critical <= 100")
    if not expected_pools or not all(map(valid_name, expected_pools)):
        raise PluginError("Provide at least one valid expected pool name")
    if len(set(expected_pools)) != len(expected_pools):
        raise PluginError("Expected pool names must be unique")


def pool_result(name, record, warning, critical):
    capacity, used = record.get("capacity"), record.get("used")
    if (
        type(capacity) is not int or type(used) is not int
        or capacity <= 0 or not 0 <= used <= capacity
    ):
        return UNKNOWN, f"{name}: invalid capacity or used count"

    used_percent = used * 100
    if used_percent >= critical * capacity:
        state = CRITICAL
    elif used_percent >= warning * capacity:
        state = WARNING
    else:
        state = OK

    # Truncate the display to avoid rounding up to a threshold not yet met.
    percent, hundredths = divmod(used_percent * 100 // capacity, 100)
    return state, (
        f"{name}: {used}/{capacity} used ({percent}.{hundredths:02d}%), "
        f"{capacity - used} free"
    )


def evaluate(pools, expected_pools, warning, critical):
    """Evaluate expected pools and include data errors in the same result."""
    if not isinstance(pools, list):
        return UNKNOWN, "Expected a JSON array of DHCP pool records"

    expected = set(expected_pools)
    records, duplicates = {}, set()
    invalid_records = 0
    for record in pools:
        name = record.get("name") if isinstance(record, dict) else None
        if not valid_name(name):
            invalid_records += 1
        elif name in expected:
            if name in records:
                duplicates.add(name)
            records[name] = record

    results = []
    for name in expected_pools:
        if name in duplicates:
            results.append((UNKNOWN, f"{name}: duplicate pool records"))
        elif name not in records:
            results.append((UNKNOWN, f"{name}: missing pool data"))
        else:
            results.append(pool_result(name, records[name], warning, critical))
    if invalid_records:
        results.append((UNKNOWN, f"Malformed pool records: {invalid_records}"))

    results.sort(key=lambda result: STATE_PRIORITY[result[0]], reverse=True)
    return results[0][0], "; ".join(
        f"{LABELS[state]} {detail}" for state, detail in results
    )


def main(argv=None):
    parser = PluginArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--warning", type=int, required=True, help="Warning threshold in percent")
    parser.add_argument("--critical", type=int, required=True, help="Critical threshold in percent")
    parser.add_argument("--pool", action="append", required=True, help="Expected pool name, repeatable")
    parser.add_argument("--snapshot", help="Local UTF-8 JSON file, defaults to stdin")
    try:
        args = parser.parse_args(argv)
        validate_settings(args.pool, args.warning, args.critical)
        pools = load_snapshot(args.snapshot, sys.stdin.buffer)
        state, detail = evaluate(pools, args.pool, args.warning, args.critical)
    except (PluginError, SnapshotError) as error:
        state, detail = UNKNOWN, str(error)
    print(f"{LABELS[state]} - {detail}")
    return state


if __name__ == "__main__":
    sys.exit(main())
