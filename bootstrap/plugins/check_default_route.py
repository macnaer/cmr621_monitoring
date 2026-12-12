#!/usr/bin/env python3
"""Nagios-compatible default IPv4 route check (standalone review draft)."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import subprocess
import tempfile

OK, CRITICAL, UNKNOWN = 0, 2, 3
TABLE = '.1.3.6.1.2.1.4.21.1'
ROW = '0.0.0.0'


def parse_route(output):
    """Return (state, detail, next_hop), without assuming an empty view is valid."""
    rows = {}
    for line in output.splitlines():
        match = re.fullmatch(r'\s*\.?1\.3\.6\.1\.2\.1\.4\.21\.1\.(\d+)\.(\d+\.\d+\.\d+\.\d+)\s*=\s*(.+?)\s*', line)
        if match:
            col, index, value = match.groups()
            if value.startswith(('No Such', 'End of MIB')):
                continue
            rows.setdefault(index, {})[int(col)] = value
    def ip_value(value):
        if not value.startswith('IpAddress:'):
            raise ValueError('not an IP address')
        return str(ipaddress.IPv4Address(value.split(':', 1)[1].strip()))
    try:
        destinations = {index for index, cols in rows.items()
                        if 1 in cols and ip_value(cols[1]) == index}
    except ValueError:
        return UNKNOWN, 'Malformed route destination data', None
    if not destinations:
        return UNKNOWN, 'No readable IPv4 routing table; SNMP support or access unconfirmed', None
    if ROW not in destinations:
        if ROW in rows:
            return UNKNOWN, 'Incomplete default route row', None
        return CRITICAL, 'No default IPv4 route in the readable table', None
    cols = rows[ROW]
    try:
        mask = ip_value(cols[11])
        hop = ip_value(cols[7])
        route_type = re.fullmatch(r'INTEGER:\s*(?:[A-Za-z_-]+\()?([0-9]+)\)?', cols[8]).group(1)
    except (KeyError, ValueError, AttributeError):
        return UNKNOWN, 'Incomplete or malformed default route data', None
    if mask != ROW or route_type == '2':
        return CRITICAL, 'No valid default IPv4 route', None
    if route_type not in ('3', '4'):
        return UNKNOWN, 'Unsupported route type', None
    if hop == ROW:
        return UNKNOWN, 'Default route has no addressable next hop', None
    if ipaddress.IPv4Address(hop).is_multicast or hop == '255.255.255.255':
        return UNKNOWN, 'Invalid next hop address', None
    return OK, 'Default IPv4 route found', hop


def run_check(host, community_file, runner=subprocess.run):
    try:
        community = Path(community_file).read_text(encoding='utf-8').strip()
        if not re.fullmatch(r'[A-Za-z0-9_.-]+', community):
            return UNKNOWN, 'SNMP community file missing or invalid'
        with tempfile.TemporaryDirectory(prefix='route-check-') as directory:
            config = Path(directory) / 'snmp.conf'
            fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as stream:
                stream.write('defCommunity ' + community + '\n')
            environment = dict(os.environ, SNMPCONFPATH=directory, LC_ALL='C')
            walk = runner(['snmpwalk', '-v2c', '-On', '-Oe', '-t', '2', '-r', '1', host, TABLE],
                          env=environment, capture_output=True, text=True, timeout=12, check=False)
        if walk.returncode != 0:
            return UNKNOWN, 'SNMP route query failed'
        state, detail, hop = parse_route(walk.stdout)
        if state != OK:
            return state, detail
        ping = runner(['ping', '-n', '-c', '1', '-W', '2', hop],
                      capture_output=True, text=True, timeout=5, check=False)
        if ping.returncode == 0:
            return OK, f'Default route found; next hop {hop} responds from monitoring host'
        if ping.returncode == 1:
            return CRITICAL, f'Next hop {hop} did not respond from monitoring host'
        return UNKNOWN, 'ICMP check could not execute correctly'
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return UNKNOWN, 'Unable to complete local SNMP or ICMP check'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-H', '--host', required=True, help='Approved monitoring target')
    parser.add_argument('--community-file', required=True, help='Runtime-only readable secret file')
    args = parser.parse_args()
    # Reject option-like hosts; no shell is used.
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.:-]*', args.host):
        state, detail = UNKNOWN, 'Invalid host argument'
    else:
        state, detail = run_check(args.host, args.community_file)
    print(f'{ {OK: "OK", CRITICAL: "CRITICAL", UNKNOWN: "UNKNOWN"}[state]} - {detail}')
    return state


if __name__ == '__main__':
    raise SystemExit(main())
