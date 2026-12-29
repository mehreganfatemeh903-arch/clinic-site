#!/bin/sh
set -eu

POLL_SECONDS="${NOTIFICATION_POLL_SECONDS:-15}"
BATCH_SIZE="${NOTIFICATION_BATCH_SIZE:-100}"

case "$POLL_SECONDS" in
    *[!0-9]*|"") echo "NOTIFICATION_POLL_SECONDS must be an integer." >&2; exit 2 ;;
esac
case "$BATCH_SIZE" in
    *[!0-9]*|"") echo "NOTIFICATION_BATCH_SIZE must be an integer." >&2; exit 2 ;;
esac

if [ "$POLL_SECONDS" -lt 5 ] || [ "$POLL_SECONDS" -gt 300 ]; then
    echo "NOTIFICATION_POLL_SECONDS must be between 5 and 300." >&2
    exit 2
fi
if [ "$BATCH_SIZE" -lt 1 ] || [ "$BATCH_SIZE" -gt 1000 ]; then
    echo "NOTIFICATION_BATCH_SIZE must be between 1 and 1000." >&2
    exit 2
fi

while true; do
    if ! python manage.py process_notifications --limit "$BATCH_SIZE"; then
        echo "Notification worker pass failed; retrying after the poll interval." >&2
    fi
    sleep "$POLL_SECONDS"
done
