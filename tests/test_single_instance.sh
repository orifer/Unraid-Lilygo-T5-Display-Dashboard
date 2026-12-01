#!/bin/bash
# Starting the loop twice must leave one copy running. Usage: bash tests/test_single_instance.sh
cd "$(dirname "$0")/.." || exit 1
S=$(mktemp -d)
start() { env CONFIG=/nonexistent EMHTTP=tests/fixtures/emhttp NOTIFY_DIR=tests/fixtures/notifications STATE_DIR="$S" \
              ESP32_IP=127.0.0.1:9 INTERVAL=600 bash script.sh > /dev/null 2>&1 & echo $!; }
alive() { kill -0 "$1" 2>/dev/null; }
fail=0
first=$(start); sleep 8
alive "$first" || { echo "FAIL: first copy died on its own"; fail=1; }
second=$(start); sleep 8
alive "$first" && { echo "FAIL: first copy still running"; fail=1; }
alive "$second" || { echo "FAIL: second copy not running"; fail=1; }
kill "$first" "$second" 2>/dev/null; rm -rf "$S"
[ $fail = 0 ] && echo "single instance test passed"
exit $fail
