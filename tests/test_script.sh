#!/bin/bash
# Runs script.sh against the fixtures and checks the payload. Usage: bash tests/test_script.sh
cd "$(dirname "$0")/.." || exit 1
F=tests/fixtures
fail=0
check() { grep -qxF "$2" <<< "$1" || { echo "FAIL [$3]: expected '$2' in:"; echo "$1"; fail=1; }; }
run() { env CONFIG=/nonexistent EMHTTP=$F/emhttp NOTIFY_DIR=$F/notifications NOTIFY_ARCHIVE=/nonexistent STATE_DIR="$STATE" "$@" bash script.sh dry-run; }

STATE=$(mktemp -d)
NOW=1796040000   # Mon 30 Nov 2026, afternoon
p=$(run NOW=$NOW)
check "$p" "MOOD=panic" "failed appdata backup is an alert"
check "$p" "DARK=1" "alert turns the top black"
check "$p" "T1=Backup failed" "alert title"
check "$p" "C4=CACHE|53%" "cache chip"
check "$p" "STREAK=-------0" "this week has a failure"

# Same failure after reading the notification (moved to archive) -> white warning
READ=$(mktemp -d); mkdir -p "$READ/unread" "$READ/archive"
cp $F/notifications/unread/Backup_*.notify "$READ/unread/"; cp $F/notifications/unread/Appdata_*.notify "$READ/archive/"
p=$(run NOW=$NOW NOTIFY_DIR="$READ")
check "$p" "MOOD=warn" "read failure is a warning"
check "$p" "DARK=0" "warning keeps the top white"
check "$p" "T3=CLEARS AFTER THE NEXT GOOD BACKUP" "warning explains when it clears"

# Only the successful rsync notification -> all good
OK=$(mktemp -d); mkdir -p "$OK/unread"; cp $F/notifications/unread/Backup_*.notify "$OK/unread/"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK")
check "$p" "MOOD=happy" "no alerts -> happy"
check "$p" "T3=MAIN 54% 39C" "main disk on the small line"
check "$p" "STREAK=-------1" "rsync OK this week"

# Backup disk spinning -> backing up
mkdir -p "$STATE/emhttp"; sed '/\["disk1"\]/,/^\[/ s/spundown="1"/spundown="0"/' $F/emhttp/disks.ini > "$STATE/emhttp/disks.ini"
p=$(env CONFIG=/nonexistent EMHTTP="$STATE/emhttp" NOTIFY_DIR="$OK" NOTIFY_ARCHIVE=/nonexistent STATE_DIR="$STATE" NOW=$NOW BACKUP_EVENTS="Backup" bash script.sh dry-run)
check "$p" "MOOD=busy" "backup disk spinning -> busy"
spun() {  # spun <seconds since spin-up> <backups.log line or ""> -> payload with the backup disk awake
    local S; S=$(mktemp -d); echo "$(( NOW - $1 )) 0" > "$S/backup_spin"; [ -n "$2" ] && echo "$2" > "$S/backups.log"
    env CONFIG=/nonexistent EMHTTP="$STATE/emhttp" NOTIFY_DIR="$OK" NOTIFY_ARCHIVE=/nonexistent STATE_DIR="$S" \
        NOW=$NOW BACKUP_EVENTS="Backup" bash script.sh dry-run; rm -rf "$S"
}
p=$(spun 7200 "$(( NOW - 9000 ))|Backup|1")
check "$p" "MOOD=busy" "a result from before the spin-up does not end it"
p=$(spun 7200 "$(( NOW - 3600 ))|Backup|1")
check "$p" "MOOD=happy" "disk still awake after the backup reported -> done"
p=$(spun 11000 "")
check "$p" "MOOD=happy" "no result after BACKUP_MAX_HOURS -> done"

# 9 days later with no new backups -> overdue alert
p=$(run NOW=$(( NOW + 9 * 86400 )) BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK")
check "$p" "T1=Backup overdue" "no backup for 9 days"

# Two people streaming from Jellyfin (one transcoding, one idle session) -> movie night
base=$(pwd -W 2>/dev/null || pwd)
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" JELLYFIN_API_KEY=test JELLYFIN_URL="file:///${base#/}/$F/jellyfin")
check "$p" "MOOD=popcorn" "jellyfin streams -> movie night"
check "$p" "T2=2 watching on Jellyfin" "counts only sessions that are playing"
check "$p" "T3=1 TRANSCODING" "counts transcodes"

# Movie night beats a read backup failure, which moves to the small line
p=$(run NOW=$NOW NOTIFY_DIR="$READ" JELLYFIN_API_KEY=test JELLYFIN_URL="file:///${base#/}/$F/jellyfin")
check "$p" "MOOD=popcorn" "movie night outranks a read backup warning"
check "$p" "T3=1 TRANSCODING   ALSO: APPDATA BACKUP FAILED" "read warning stays on the small line"
rm -rf "$READ"

READ=$(mktemp -d); mkdir -p "$READ/unread" "$READ/archive"
cp $F/notifications/unread/Backup_*.notify "$READ/unread/"; cp $F/notifications/unread/Appdata_*.notify "$READ/archive/"
# Appdata Backup notifications that are not a finished backup must not clear the failure
note() { printf 'timestamp=%s\nevent="Appdata Backup"\nsubject="%s"\ndescription="%s"\nimportance="normal"\n' "$2" "$3" "$4" > "$1/Appdata_Backup_$2.notify"; }
note "$READ/archive" 1796020000 "Appdata Backup" "Still running"
note "$READ/archive" 1796021000 "Appdata Backup" "Container 'plex' updated!"
p=$(run NOW=$NOW NOTIFY_DIR="$READ")
check "$p" "T1=Backup failed" "'still running' and 'updated' are not a good backup"

# ...but its success notification ("Backup done") does
note "$READ/archive" 1796030000 "Appdata Backup" "Backup done [0h, 12m]!"
p=$(run NOW=$NOW NOTIFY_DIR="$READ")
check "$p" "MOOD=happy" "appdata success clears the failure"
check "$p" "T2=Backups OK, 6h ago" "shows the older of the two jobs' last good backup"

# Read notifications that Unraid moved to the archive on the flash drive count too
ARCH=$(mktemp -d); mv "$READ"/archive/* "$ARCH"/
p=$(run NOW=$NOW NOTIFY_DIR="$READ" NOTIFY_ARCHIVE="$ARCH")
check "$p" "MOOD=happy" "reads the flash archive"
rm -rf "$ARCH"
rm -rf "$READ"

# A year together with no alerts -> glasses, and the newest achievement earns a medal for a day
M=$(mktemp -d); echo $(( NOW - 400 * 86400 )) > "$M/born"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M")
check "$p" "ACC=glasses,medal" "glasses after a year, medal for a new achievement"
check "$p" "T3=ACHIEVEMENT: 100 DAYS WITHOUT AN ALERT!" "announces the newest achievement"
rm -rf "$M"

# 10 good backups -> achievement
M=$(mktemp -d); for i in $(seq 1 10); do echo "$(( 1790000000 + i ))|Backup|1"; done > "$M/backups.log"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M")
check "$p" "T3=ACHIEVEMENT: 10 GOOD BACKUPS!" "backup count achievement"
rm -rf "$M"

# Unraid upgraded since last run -> hat with the new version for a week
M=$(mktemp -d); echo "7.3.6 0" > "$M/version"; echo 'version="7.4.0"' > "$M/unraid-version"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M" UNRAID_VERSION_FILE="$M/unraid-version")
check "$p" "HAT=7.4" "hat shows the new major.minor"
check "$p" "T3=UPGRADED TO UNRAID 7.4.0 - NEW HAT!" "upgrade news for a day"
rm -rf "$M"

# Sunday evening -> diary with the week's backups, scares and cache growth
M=$(mktemp -d); echo "2026-11-29 400000000" > "$M/cache_history"
p=$(run NOW=$(date -d "2026-12-06 20:00" +%s) BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M")
check "$p" "T2=Dear diary, this week:" "diary on Sunday evening"
check "$p" "T3=1 BACKUP   0 SCARES   CACHE +112 GB" "diary content"
rm -rf "$M"

# Idle activities: one at a time, fitting the hour and the weather, kept for 15 minutes, never twice in a row
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK")
check "$p" "MOOD=happy" "an activity is still the happy state"
grep -qE '^DO=(coffee|reading|music|juggle|workout|plant|snack|stars|wink|)$' <<< "$p" || { echo "FAIL [activity]: $p"; fail=1; }
p=$(run NOW=$NOW)
check "$p" "DO=" "no activity during an alert"
M=$(mktemp -d); echo "$(( NOW / 900 )) juggle|Juggling bits" > "$M/activity"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M")
check "$p" "DO=juggle" "keeps the activity for its 15 minutes"
check "$p" "T1=Juggling bits" "activity caption is the title"
echo "$(( NOW / 900 - 1 )) juggle|Juggling bits" > "$M/activity"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M")
grep -qx 'DO=juggle' <<< "$p" && { echo "FAIL [new activity after 15 minutes]"; fail=1; }
echo "12 61 1" > "$M/weather"; rm -f "$M/activity"   # raining: umbrella, so nothing above the head
seen=""
for i in $(seq 0 19); do   # every 30 minutes between 9:00 and 19:00
    p=$(run NOW=$(( $(date -d "2026-12-01 09:00" +%s) + i * 1800 )) BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M" LATITUDE=1 LONGITUDE=1)
    seen="$seen $(sed -n 's/^DO=//p' <<< "$p")"
done
[[ " $seen " =~ \ (music|juggle|workout|stars)\  ]] && { echo "FAIL [umbrella leaves no room above the head]:$seen"; fail=1; }
rm -rf "$M"
M=$(mktemp -d); T=$(date -d "2026-12-01 15:00" +%s); echo "$(( T / 900 )) coffee|Coffee break" > "$M/activity"
p=$(run NOW=$T BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK" STATE_DIR="$M")
grep -qx 'DO=coffee' <<< "$p" && { echo "FAIL [coffee only in the morning]"; fail=1; }
rm -rf "$M"

# 03:00 -> sleeping
p=$(run NOW=$(date -d "2026-12-01 03:00" +%s) BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK")
check "$p" "MOOD=sleep" "night mode between 1 and 7"

# Rebooted 2h ago without a goodbye -> hurt
echo "$(( NOW - 7300 )) $(( NOW - 7200 ))" > "$STATE/crashed"
p=$(run NOW=$NOW BACKUP_EVENTS="Backup" NOTIFY_DIR="$OK")
check "$p" "MOOD=hurt" "unclean reboot shows the bandage"
rm -f "$STATE/crashed"

rm -rf "$STATE" "$OK"
[ $fail = 0 ] && echo "all script tests passed"
exit $fail
