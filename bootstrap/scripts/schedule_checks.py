#!/usr/bin/env python3
"""Schedule an immediate check of every enabled device and its services.

Usage:
    schedule_checks.py <livestatus socket> <inventory file>

After a deployment the core spreads the first checks of new services over
their check interval, so a new service stays PENDING for up to an hour. The
script sends SCHEDULE_FORCED_HOST_CHECK and SCHEDULE_FORCED_HOST_SVC_CHECKS
through Livestatus for every enabled device, the same as Force Check in
Thruk, so every service reports a real state within seconds.

The pipeline calls it after the verification. A failure only prints a
warning, it never fails the deployment.
"""

import re
import socket
import sys
import time

import yaml

# Host names reach a Livestatus command line, only plain names are allowed
HOST_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def send_command(socket_path, command):
    """Send one external command through the Livestatus socket."""
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(15)
    try:
        connection.connect(socket_path)
        connection.sendall("COMMAND [{0}] {1}\n\n".format(int(time.time()), command).encode("utf-8"))
        connection.shutdown(socket.SHUT_WR)
    finally:
        connection.close()


def enabled_devices(inventory_path):
    """Return the ids of the devices that are enabled in the inventory."""
    with open(inventory_path, "r", encoding="utf-8") as handle:
        inventory = yaml.safe_load(handle)
    return [device["id"] for device in inventory.get("devices", []) if device.get("enabled")]


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    socket_path, inventory_path = sys.argv[1], sys.argv[2]
    now = int(time.time())
    scheduled = 0
    for host in enabled_devices(inventory_path):
        if not HOST_NAME_RE.match(host):
            print("Skipped the host name {0!r}, it contains unexpected characters".format(host))
            continue
        try:
            send_command(socket_path, "SCHEDULE_FORCED_HOST_CHECK;{0};{1}".format(host, now))
            send_command(socket_path, "SCHEDULE_FORCED_HOST_SVC_CHECKS;{0};{1}".format(host, now))
        except OSError as error:
            # One host must not stop the scheduling of the others
            print("Could not schedule the checks of {0}: {1}".format(host, error))
            continue
        scheduled += 1
    print("Scheduled an immediate check of {0} hosts and their services".format(scheduled))
    return 0


if __name__ == "__main__":
    sys.exit(main())
