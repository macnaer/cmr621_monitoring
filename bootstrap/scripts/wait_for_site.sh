#!/bin/sh
# Wait until the OMD site of the monitoring container reports the core running.
#
# The startup script of the container runs the Ansible drop-in before it starts
# the site, so a running core also means that the configuration was applied.
#
# Usage:
#   wait_for_site.sh [compose project] [attempts] [interval in seconds]

set -eu

project="${1:-cmr621_monitoring}"
attempts="${2:-36}"
interval="${3:-5}"

attempt=1
while [ "$attempt" -le "$attempts" ]; do
    if docker compose -p "$project" exec -T monitoring su - demo -c 'omd status' \
        | grep -q 'naemon:.*running'; then
        echo 'The OMD site is running'
        exit 0
    fi
    echo "waiting for the OMD site, attempt $attempt"
    attempt=$((attempt + 1))
    sleep "$interval"
done

echo 'The OMD site did not start within the timeout'
exit 1
