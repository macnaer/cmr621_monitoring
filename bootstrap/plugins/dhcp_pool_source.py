"""Read normalized DHCP pool snapshots from a local file or standard input."""

import json
from pathlib import Path


class SnapshotError(Exception):
    """The snapshot could not be read or decoded."""


def unique_object(pairs):
    """Reject duplicate JSON fields before the last value can overwrite them."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def reject_constant(_value):
    raise ValueError("Non-finite JSON number")


def load_snapshot(path, stdin):
    """Return decoded JSON from a file or from a binary input stream."""
    try:
        payload = Path(path).read_bytes() if path is not None else stdin.read()
        return json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
    except (OSError, ValueError, RecursionError) as error:
        raise SnapshotError("Cannot read a valid DHCP pool snapshot") from error
