#!/usr/bin/env python3
"""Verify that the running core uses the configuration of the repository.

The files in the site can be correct while the core still runs an older
configuration. This script compares the state of the core, read from the
Livestatus API, with the inventory in the repository:

- every device of the inventory has to be known by the core,
- its host groups have to match the inventory,
- the active checks have to be enabled exactly for the enabled devices,
- the contact of the inventory has to be assigned to the host,
- every host group of the configuration has to be loaded by the core.

Usage:
    check_applied_state.py <livestatus socket> <inventory file> <hostgroups file>

Exit codes:
    0   the core matches the inventory
    1   the core differs from the inventory
    2   the Livestatus socket could not be read
"""

import json
import socket
import sys

import yaml


def query(socket_path, table, columns):
    """Return the rows of a Livestatus table as a list of dictionaries."""
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(15)
    try:
        # Livestatus omits the row of the column names as soon as Columns: is
        # used. ColumnHeaders: on brings it back, the row is needed to map the
        # values of a row to their column.
        request = "GET {0}\nColumns: {1}\nColumnHeaders: on\nOutputFormat: json\n".format(
            table, " ".join(columns)
        )
        connection.connect(socket_path)
        connection.sendall(request.encode("utf-8"))
        # The Livestatus socket waits for the client to signal the end of the
        # request by closing the write side of the connection.
        connection.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            data = connection.recv(65536)
            if not data:
                break
            chunks.append(data)
    except OSError as error:
        raise RuntimeError("could not query {0}: {1}".format(socket_path, error))
    finally:
        connection.close()
    payload = b"".join(chunks).decode("utf-8").strip()
    if not payload:
        raise RuntimeError("the Livestatus socket returned an empty response")
    try:
        rows = json.loads(payload)
    except ValueError as error:
        raise RuntimeError("unexpected response from {0}: {1}".format(socket_path, error))
    if not rows:
        return []
    header = rows[0]
    return [dict(zip(header, row)) for row in rows[1:]]


def as_list(value):
    """Return a Livestatus column as a list of strings."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [item.strip() for item in str(value).split(",") if item.strip()]


def load_inventory(path):
    """Return the inventory of the repository."""
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def defined_hostgroups(path):
    """Return the host group names of a Naemon host group file."""
    names = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "hostgroup_name":
                names.append(parts[1])
    return names


def expected_hosts(inventory):
    """Return the hosts the inventory expects, keyed by their host name."""
    hosts = {}
    for device in inventory.get("devices") or []:
        if not device.get("address"):
            continue
        hosts[device["id"]] = {
            "groups": set(device.get("hostgroups") or []),
            "checks": bool(device.get("enabled")),
            "kind": device.get("kind"),
        }
    return hosts


def main():
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    socket_path, inventory_path, hostgroups_path = sys.argv[1:]

    try:
        inventory = load_inventory(inventory_path)
        groups = defined_hostgroups(hostgroups_path)
    except OSError as error:
        print("Configuration error: {0}".format(error), file=sys.stderr)
        return 2

    try:
        hosts = query(
            socket_path,
            "hosts",
            ["name", "groups", "active_checks_enabled", "contacts"],
        )
        hostgroups = query(socket_path, "hostgroups", ["name", "members"])
    except RuntimeError as error:
        print("Livestatus error: {0}".format(error), file=sys.stderr)
        return 2

    contact = inventory.get("admin_contact") or "omdadmin"
    expected = expected_hosts(inventory)
    errors = []
    notes = []
    known = {host["name"]: host for host in hosts}

    for name in sorted(expected):
        want = expected[name]
        host = known.get(name)
        if host is None:
            errors.append("{0} is not known by the core".format(name))
            continue
        groups_of_host = set(as_list(host.get("groups")))
        if groups_of_host != want["groups"]:
            errors.append(
                "{0} is in the groups {1}, the inventory expects {2}".format(
                    name,
                    ",".join(sorted(groups_of_host)) or "none",
                    ",".join(sorted(want["groups"])) or "none",
                )
            )
        checks = str(host.get("active_checks_enabled")) in ("1", "true", "yes")
        if checks != want["checks"]:
            errors.append(
                "{0} has active_checks_enabled={1}, the inventory expects {2}".format(
                    name, checks, want["checks"]
                )
            )
        if contact not in as_list(host.get("contacts")):
            errors.append(
                "{0} has no contact {1}, the host groups stay hidden in the web "
                "interface".format(name, contact)
            )

    loaded = {group["name"]: group for group in hostgroups}
    for group in groups:
        entry = loaded.get(group)
        if entry is None:
            errors.append("the host group {0} is not loaded by the core".format(group))
            continue
        members = as_list(entry.get("members"))
        if not members:
            notes.append(
                "the host group {0} has no monitored host and stays invisible in "
                "the web interface".format(group)
            )
    for group in sorted(loaded):
        if group not in groups:
            errors.append(
                "the core knows the host group {0}, the configuration does not "
                "define it".format(group)
            )

    print("Hosts known by the core: {0}".format(len(known)))
    print("Hosts expected by the inventory: {0}".format(len(expected)))
    print("Host groups defined: {0}, loaded by the core: {1}".format(
        len(groups), len(loaded)))
    print("")

    for note in notes:
        print("Note: {0}".format(note))
    if notes:
        print("")

    if errors:
        print("The core does not match the inventory:")
        for error in errors:
            print("  {0}".format(error))
        return 1

    print("The core matches the inventory.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
