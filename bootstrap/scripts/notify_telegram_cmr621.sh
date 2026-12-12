#!/usr/bin/env bash
# Send a Naemon host or service notification to the Telegram chat of the CMR621
# monitoring. Invoked by the notification commands in
# bootstrap/nagios/notifications.cfg.
#
# Arguments (all plain Naemon macros, never secret values):
#   1 kind                 host | service
#   2 notification_type    PROBLEM | RECOVERY | ...
#   3 host_name
#   4 host_alias
#   5 title                service description, or "Host check" for hosts
#   6 state                HOSTSTATE / SERVICESTATE
#   7 output               the plugin output of the failing check
#   8 long_date_time
#
# The bot token and the chat id are read from secrets/.env, mounted read-only
# at /run/cmr621-secrets (the same file that feeds the Jenkins credentials).
# When the file or a key is absent the script logs a warning and exits 0, so
# the monitoring alerts degrade gracefully instead of failing the core. The
# token never reaches the process arguments or the logs: curl receives the
# request URL through a private config file with mode 0600 that is removed
# afterwards.

set -eu

# Everything this script creates below is private by default.
umask 077

kind="${1:-service}"
notification_type="${2:-PROBLEM}"
host_name="${3:-}"
host_alias="${4:-}"
title="${5:-}"
state="${6:-}"
output="${7:-}"
long_date_time="${8:-}"

telegram_env=/run/cmr621-secrets/.env

if [ ! -f "$telegram_env" ]; then
    echo "notify_telegram_cmr621: $telegram_env is missing, notification skipped" >&2
    exit 0
fi

# secrets/.env carries one KEY=value pair per line. Both keys mirror the
# Jenkins Secret text credentials of the same names.
token="$(sed -n 's/^[[:space:]]*TELEGRAM_TOKEN_CMR621=[[:space:]]*\(.*\)[[:space:]]*$/\1/p' "$telegram_env" | tr -d '\r' | head -n 1)"
chat_id="$(sed -n 's/^[[:space:]]*TELEGRAM_CHAT_ID_CMR621=[[:space:]]*\(.*\)[[:space:]]*$/\1/p' "$telegram_env" | tr -d '\r' | head -n 1)"

if [ -z "$token" ] || [ -z "$chat_id" ]; then
    echo "notify_telegram_cmr621: TELEGRAM_TOKEN_CMR621 or TELEGRAM_CHAT_ID_CMR621 missing in $telegram_env, notification skipped" >&2
    exit 0
fi

case "$state" in
    OK|UP)              emoji="🟢" ;;
    WARNING)            emoji="⚠️" ;;
    CRITICAL|DOWN)      emoji="🔴" ;;
    UNKNOWN|UNREACHABLE) emoji="❓" ;;
    *)                  emoji="ℹ️" ;;
esac

tmp_dir="$(mktemp -d)"
trap 'rm -rf "$tmp_dir"' EXIT
message_file="$tmp_dir/message.txt"
config_file="$tmp_dir/curl.config"

if [ "$kind" = "host" ]; then
    {
        printf '%s CMR621 %s — %s\n' "$emoji" "$state" "${host_alias:-$host_name}"
        printf 'Host: %s\n' "$host_name"
        printf 'State: %s\n' "$state"
        printf 'Output: %s\n' "$output"
        printf 'Time: %s\n' "$long_date_time"
    } > "$message_file"
else
    {
        printf '%s CMR621 %s — %s / %s\n' "$emoji" "$state" "${host_alias:-$host_name}" "$title"
        printf 'Host: %s\n' "$host_name"
        printf 'Service: %s\n' "$title"
        printf 'State: %s\n' "$state"
        printf 'Output: %s\n' "$output"
        printf 'Time: %s\n' "$long_date_time"
    } > "$message_file"
fi

# The token belongs into the request URL only, and that URL lives in a private
# config file, so the token never shows up in ps or in the logs.
printf 'url = "https://api.telegram.org/bot%s/sendMessage"\ndata-urlencode = "chat_id=%s"\n' \
    "$token" "$chat_id" > "$config_file"
chmod 600 "$config_file"

curl -sS -f --max-time 20 --config "$config_file" \
    --data-urlencode "text@$message_file" >/dev/null
