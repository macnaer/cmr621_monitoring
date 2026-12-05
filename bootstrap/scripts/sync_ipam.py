#!/usr/bin/env python3
"""Compare the Git inventory with the IPAM and regenerate the device list.

The IPAM is the source of the network devices. This script reads it, leaves
out the workstations and classifies the remaining devices into the Naemon host
groups. The result is printed as a table and as a diff against the inventory in
the repository, so a change in the IPAM can be reviewed before the inventory
is updated.

Usage:
    sync_ipam.py [--url URL] [--inventory PATH] [--emit]

Options:
    --url URL         the IPAM endpoint of the address list
                      (default: http://10.7.99.101:8000/api/ip-addresses/)
    --inventory PATH  the inventory file to compare against
                      (default: bootstrap/inventory/devices.yml)
    --emit            print the YAML fragment for the devices that are missing
                      from the inventory and exit

Exit codes:
    0   the inventory matches the IPAM
    1   the inventory differs from the IPAM
    2   the IPAM could not be read
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

import yaml

DEFAULT_URL = "http://10.7.99.101:8000/api/ip-addresses/"
DEFAULT_INVENTORY = os.path.join("bootstrap", "inventory", "devices.yml")

# A device belongs to a host group when it carries every tag of the rule.
GROUP_RULES = (
    ("cisco", "router", "cisco_routers"),
    ("cisco", "switch", "cisco_switches"),
    ("mikrotik", "router", "mikrotik_routers"),
    ("mikrotik", "WI-FI", "mikrotik_wifi_caps"),
)

# The umbrella group of every network device.
NETWORK_GROUP = "network_devices"
CAMERA_GROUP = "ip_cameras"

# Tags that mark a device as a camera.
CAMERA_TAGS = ("camera", "hikvision", "ip-camera")

# The IPAM tag that marks a workstation. Workstations are not monitored.
WORKSTATION_TAG = "pc"


def fetch(url, timeout):
    """Return the parsed JSON document of the given URL."""
    request = urllib.request.Request(url, headers={"User-Agent": "cmr621-sync-ipam"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError("{0} returned HTTP {1}".format(url, error.code))
    except urllib.error.URLError as error:
        raise RuntimeError("{0} is not reachable: {1}".format(url, error.reason))
    except ValueError as error:
        raise RuntimeError("{0} did not return valid JSON: {1}".format(url, error))


def tag_slugs(record):
    """Return the tag slugs of an IPAM record in a stable order."""
    slugs = [(tag.get("slug") or "") for tag in (record.get("tags") or [])]
    return sorted(slugs, key=lambda slug: slug.lower())


def is_workstation(record):
    """Return True when the record describes a workstation."""
    return WORKSTATION_TAG in tag_slugs(record)


def is_camera(record):
    """Return True when the record describes a camera."""
    slugs = tag_slugs(record)
    return any(tag in slugs for tag in CAMERA_TAGS)


def classify(record):
    """Return the host groups of an IPAM record.

    A device can belong to more than one group, a MikroTik WiFi controller
    carries both the router and the WI-FI tag.
    """
    slugs = set(tag_slugs(record))
    if is_camera(record):
        return [CAMERA_GROUP]
    groups = [NETWORK_GROUP]
    for rule in GROUP_RULES:
        if all(tag in slugs for tag in rule[:-1]):
            groups.append(rule[-1])
    return groups


def vendor_of(record):
    """Return the vendor of an IPAM record."""
    slugs = set(tag_slugs(record))
    if is_camera(record):
        return "hikvision"
    if "cisco" in slugs:
        return "cisco"
    if "mikrotik" in slugs:
        return "mikrotik"
    return "unknown"


def network_records(records):
    """Return the records that are not workstations."""
    return [record for record in records if not is_workstation(record)]


def load_inventory(path):
    """Return the devices of the inventory file."""
    with open(path, "r", encoding="utf-8") as handle:
        inventory = yaml.safe_load(handle) or {}
    return inventory.get("devices") or []


def expected_entry(record):
    """Return the inventory entry that an IPAM record should produce."""
    return {
        "id": record.get("dns_name") or record.get("address"),
        "address": record.get("address"),
        "ipam_tags": tag_slugs(record),
        "hostgroups": classify(record),
        "vendor": vendor_of(record),
        "kind": "camera" if is_camera(record) else "network",
    }


def compare(records, devices):
    """Compare the IPAM records with the inventory.

    Returns a tuple of the differences that have to be fixed and of the notes
    that are informational only.
    """
    differences = []
    notes = []
    by_id = {device["id"]: device for device in devices}
    managed = {device["id"]: device for device in devices if device.get("ipam_address")}

    for record in records:
        entry = expected_entry(record)
        device = by_id.get(entry["id"])
        if device is None:
            differences.append(("missing", entry["id"], "not in the inventory"))
            continue
        if not device.get("ipam_address"):
            differences.append(
                ("unmanaged", entry["id"], "has no ipam_address in the inventory")
            )
            continue
        if device.get("ipam_address") != entry["address"]:
            differences.append(
                (
                    "ipam_address",
                    entry["id"],
                    "inventory {0}, IPAM {1}".format(
                        device.get("ipam_address"), entry["address"]
                    ),
                )
            )
        if sorted(device.get("ipam_tags") or []) != sorted(entry["ipam_tags"]):
            differences.append(
                (
                    "ipam_tags",
                    entry["id"],
                    "inventory {0}, IPAM {1}".format(
                        device.get("ipam_tags"), entry["ipam_tags"]
                    ),
                )
            )
        if sorted(device.get("hostgroups") or []) != sorted(entry["hostgroups"]):
            differences.append(
                (
                    "hostgroups",
                    entry["id"],
                    "inventory {0}, IPAM {1}".format(
                        device.get("hostgroups"), entry["hostgroups"]
                    ),
                )
            )
        if device.get("address") != entry["address"]:
            notes.append(
                (
                    "address",
                    entry["id"],
                    "monitored {0}, IPAM {1}".format(
                        device.get("address"), entry["address"]
                    ),
                )
            )

    ipam_ids = {expected_entry(record)["id"] for record in records}
    for device_id in sorted(managed):
        if device_id not in ipam_ids:
            differences.append(("removed", device_id, "not in the IPAM anymore"))
    return differences, notes


def print_report(records, differences, notes):
    """Print the classified devices and the differences to the inventory."""
    groups = {}
    for record in records:
        for group in classify(record):
            groups.setdefault(group, []).append(
                record.get("dns_name") or record.get("address")
            )

    print("IPAM devices without a workstation tag: {0}".format(len(records)))
    print("")
    for group in sorted(groups):
        members = sorted(groups[group])
        print("{0} ({1}):".format(group, len(members)))
        for member in members:
            print("  {0}".format(member))
    print("")

    if notes:
        print("Notes, the monitored address differs from the IPAM address:")
        for kind, device_id, detail in notes:
            print("  {0:<12} {1}: {2}".format(kind, device_id, detail))
        print("")

    if not differences:
        print("The inventory matches the IPAM.")
        return
    print("Differences between the inventory and the IPAM:")
    for kind, device_id, detail in differences:
        print("  {0:<12} {1}: {2}".format(kind, device_id, detail))


def emit(records, devices):
    """Print the YAML fragment for the devices missing from the inventory."""
    known = {device["id"] for device in devices}
    for record in sorted(records, key=lambda item: item.get("dns_name") or ""):
        entry = expected_entry(record)
        if not entry["id"] or entry["id"] in known:
            continue
        sys.stdout.write(
            "  - id: {0}\n"
            "    alias: {0}\n"
            "    kind: {1}\n"
            "    vendor: {2}\n"
            "    address: {3}\n"
            "    enabled: false\n"
            "    snmp_profile: network_ro\n"
            "    ipam_address: {3}\n"
            "    ipam_tags: [{4}]\n"
            "    hostgroups: [{5}]\n".format(
                entry["id"],
                entry["kind"],
                entry["vendor"],
                entry["address"],
                ", ".join(entry["ipam_tags"]),
                ", ".join(entry["hostgroups"]),
            )
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL, help="the IPAM address endpoint")
    parser.add_argument(
        "--inventory", default=DEFAULT_INVENTORY, help="the inventory file to compare"
    )
    parser.add_argument("--timeout", type=int, default=20, help="request timeout")
    parser.add_argument(
        "--emit", action="store_true", help="print the YAML fragment and exit"
    )
    arguments = parser.parse_args()

    try:
        records = network_records(fetch(arguments.url, arguments.timeout))
    except RuntimeError as error:
        print("IPAM error: {0}".format(error), file=sys.stderr)
        return 2

    try:
        devices = load_inventory(arguments.inventory)
    except OSError as error:
        print("Inventory error: {0}".format(error), file=sys.stderr)
        return 2

    if arguments.emit:
        emit(records, devices)
        return 0

    differences, notes = compare(records, devices)
    print_report(records, differences, notes)
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
