#!/bin/sh
# Verify that the running container uses the configuration of the given revision.
#
# The container is recreated for every deployment and the Ansible playbook in
# the container applies the configuration that is mounted from the workspace.
# The rendered configuration records the revision it was generated from, the
# copied files are compared with the workspace byte by byte.
#
# Usage:
#   verify_applied_config.sh <compose project> <revision> <workspace>

set -eu

project="${1:-cmr621_monitoring}"
revision="${2:-unknown}"
workspace="${3:-.}"

site="/omd/sites/demo/etc/naemon/conf.d"

fail() {
    echo "$1" >&2
    exit 1
}

echo "verifying that the configuration of revision $revision is applied"

# The rendered file carries the revision it was generated from.
if ! docker compose -p "$project" exec -T monitoring \
    grep -q "revision $revision" "$site/cmr621-devices.cfg"; then
    fail "the generated configuration does not carry revision $revision"
fi

# The copied files have to be identical to the ones in the workspace.
check_copied_file() {
    source_file="$1"
    target_file="$2"
    expected=$(sha256sum "$source_file" | cut -d' ' -f1 | tr -d '\\')
    actual=$(docker compose -p "$project" exec -T monitoring \
        sha256sum "$target_file" | cut -d' ' -f1 | tr -d '\\')
    if [ "$expected" != "$actual" ]; then
        fail "$target_file in the container differs from $source_file"
    fi
}

check_copied_file "$workspace/bootstrap/nagios/hostgroups.cfg" "$site/cmr621-hostgroups.cfg"
check_copied_file "$workspace/bootstrap/nagios/commands.cfg" "$site/cmr621-commands.cfg"
check_copied_file "$workspace/bootstrap/plugins/check_stp_changes_cmr621.py" "/omd/sites/demo/local/lib/nagios/plugins/check_stp_changes_cmr621"
check_copied_file "$workspace/bootstrap/plugins/check_mikrotik_wifi_cmr621.py" "/omd/sites/demo/local/lib/nagios/plugins/check_mikrotik_wifi_cmr621"

echo "the configuration of revision $revision is applied"
