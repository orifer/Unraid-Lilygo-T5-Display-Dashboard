#!/bin/bash
# Collects Unraid status, decides what the e-paper pet should show, and sends it to the display.
#
#   script.sh            run forever, every $INTERVAL s   (User Scripts: "At Startup of Array")
#   script.sh goodbye    mark a clean shutdown + wave bye  (User Scripts: "At Stopping of Array")
#   script.sh dry-run    print one payload and exit, changes nothing
#
# Settings: copy epaper.cfg.example to $CONFIG and edit it.

CONFIG=${CONFIG:-/boot/config/plugins/epaper-dashboard/epaper.cfg}
[ -f "$CONFIG" ] && . "$CONFIG"

: "${ESP32_IP:=192.168.1.5}"
: "${MAIN_DISK:=disk2}" "${BACKUP_DISK:=disk1}" "${CACHE_DISK:=cache}"
: "${INTERVAL:=300}" "${NIGHT_START:=1}" "${NIGHT_END:=7}"
: "${BACKUP_EVENTS:=Backup|Appdata Backup}"   # notification "event" names of the backup jobs
: "${BACKUP_MAX_HOURS:=3}" "${BACKUP_MAX_DAYS:=8}" "${HDD_HOT:=50}" "${SSD_HOT:=70}" "${CPU_HOT:=80}" "${FULL_PCT:=90}"
: "${CPU_SENSOR:=CPU}"                         # first `sensors` line matching this is the CPU temp
: "${JELLYFIN_URL:=}" "${JELLYFIN_API_KEY:=}" "${LATITUDE:=}" "${LONGITUDE:=}"
: "${EMHTTP:=/var/local/emhttp}" "${NOTIFY_DIR:=/tmp/notifications}" "${UNRAID_VERSION_FILE:=/etc/unraid-version}"
: "${NOTIFY_ARCHIVE:=/boot/config/plugins/dynamix/notifications/archive}"   # where Unraid keeps read ones
: "${STATE_DIR:=/mnt/cache/appdata/epaper-dashboard}"

now() { echo "${NOW:-$(date +%s)}"; }       # NOW is overridable for tests
hm() { date -d "@$1" +%H:%M; }
dow_hm() { date -d "@$1" '+%a %H:%M'; }
ago() {
    local s=$(( $(now) - $1 ))
    if   [ $s -lt 3600 ];  then echo "$(( s / 60 ))m ago"
    elif [ $s -lt 86400 ]; then echo "$(( s / 3600 ))h ago"
    else echo "$(( s / 86400 ))d ago"; fi
}

disk() {  # disk <section> <field>  ->  value from disks.ini
    awk -v s="[\"$1\"]" -v k="$2" '$0==s{f=1;next} /^\[/{f=0}
        f && index($0, k "=")==1 {v=substr($0, length(k)+2); gsub(/"/,"",v); print v; exit}' "$EMHTTP/disks.ini"
}
used_pct() { local u s; u=$(disk "$1" fsUsed); s=$(disk "$1" fsSize); [ -n "$s" ] && [ "$s" -gt 0 ] && echo $(( u * 100 / s )); }

disks_table() {  # name status numErrors temp rotational, one line per present disk
    awk '/^\["/ {if (n) print n, st, err, t, rot; n=substr($0,3,length($0)-4); st=err=t=rot="-"; next}
        {k=substr($0,1,index($0,"=")-1); v=substr($0,index($0,"=")+1); gsub(/"/,"",v); if (v=="") v="-"}
        k=="status"{st=v} k=="numErrors"{err=v} k=="temp"{t=v} k=="rotational"{rot=v}
        END{if (n) print n, st, err, t, rot}' "$EMHTTP/disks.ini" | grep -v ' DISK_NP'
}

notifications() {  # ts|event|importance|subject|description|unread   for every unread and read notification
    local f
    for f in "$NOTIFY_DIR"/unread/*.notify "$NOTIFY_DIR"/archive/*.notify "$NOTIFY_ARCHIVE"/*.notify; do
        [ -f "$f" ] || continue
        awk -v u="$([[ $f == "$NOTIFY_DIR"/unread/* ]] && echo 1 || echo 0)" '
            {k=substr($0,1,index($0,"=")-1); v=substr($0,index($0,"=")+1); gsub(/^"|"$/,"",v); gsub(/\|/,"/",v); a[k]=v}
            END{print a["timestamp"] "|" a["event"] "|" a["importance"] "|" a["subject"] "|" a["description"] "|" u}' "$f"
    done | sort -u
}

record_backups() {  # keep every backup result in $STATE_DIR/backups.log (ts|event|1 ok / 0 failed)
    local log="$STATE_DIR/backups.log"
    touch "$log"
    # A failure is an alert or warning. A success has to say so: backup jobs also send normal notifications
    # that are not a finished backup (Appdata Backup: "Still running", "Container ... updated!").
    notifications | awk -F'|' -v ev="$BACKUP_EVENTS" '
        BEGIN{n=split(ev, e, "|"); for (i=1;i<=n;i++) want[e[i]]=1}
        !want[$2] {next}
        $3=="alert" || $3=="warning" {print $1 "|" $2 "|0"; next}
        tolower($4 " " $5) ~ /success|done|complete/ {print $1 "|" $2 "|1"}' | cat "$log" - | sort -u -t'|' -k1,2 > "$log.new"
    cmp -s "$log" "$log.new" && rm "$log.new" || mv "$log.new" "$log"   # write only when changed
}

streak() {  # last 8 weeks, oldest first: 1 = all OK, 0 = a failure, - = no backup that week
    awk -F'|' -v now="$(now)" '{w=int((now-$1)/604800); if (w<8) {if ($3=="0") bad[w]=1; else ok[w]=1}}
        END{for (w=7;w>=0;w--) printf "%s", (bad[w] ? "0" : ok[w] ? "1" : "-"); print ""}' "$STATE_DIR/backups.log"
}

weather() {  # cached for 30 min: "temp code is_day"
    [ -n "$LATITUDE" ] && [ -n "$LONGITUDE" ] || return
    local f="$STATE_DIR/weather" json
    if [ ! -f "$f" ] || [ $(( $(now) - $(stat -c %Y "$f") )) -gt 1800 ]; then
        json=$(curl -s -m 10 "https://api.open-meteo.com/v1/forecast?latitude=$LATITUDE&longitude=$LONGITUDE&current=temperature_2m,weather_code,is_day")
        local t c d
        t=$(echo "$json" | grep -o '"temperature_2m":-\?[0-9.]*' | tail -1 | cut -d: -f2)
        c=$(echo "$json" | grep -o '"weather_code":[0-9]*' | tail -1 | cut -d: -f2)
        d=$(echo "$json" | grep -o '"is_day":[01]' | tail -1 | cut -d: -f2)
        [ -n "$t" ] && [ -n "$c" ] && echo "${t%.*} $c ${d:-1}" > "$f"
    fi
    cat "$f" 2>/dev/null
}

weather_word() {
    case $1 in
        0|1) echo CLEAR ;; 2|3) echo CLOUDY ;; 45|48) echo FOG ;;
        5[1-9]|6[0-7]|8[0-2]) echo RAIN ;; 7[1-7]|85|86) echo SNOW ;; 9[5-9]) echo STORM ;; *) echo "" ;;
    esac
}

build() {  # prints the payload; $1 = mode (loop|goodbye)
    local t; t=$(now)
    mkdir -p "$STATE_DIR"
    record_backups

    # --- measurements ---
    local cpu ram ctemp up apps
    cpu=$(top -bn1 2>/dev/null | awk '/Cpu\(s\)/{for (i=1;i<=NF;i++) if ($i ~ /^id/) print int(100 - $(i-1))}')
    ram=$(free 2>/dev/null | awk '/^Mem:/{print int($3 * 100 / $2)}')
    ctemp=$(sensors 2>/dev/null | grep -m1 "$CPU_SENSOR" | grep -o '+[0-9]*' | head -1 | tr -d +)
    up=$(awk '{d=int($1/86400); h=int($1%86400/3600); print d "D " h "H"}' /proc/uptime 2>/dev/null)
    apps=$(docker ps -q 2>/dev/null | wc -l)/$(docker ps -aq 2>/dev/null | wc -l)
    local main_pct main_temp cache_pct
    main_pct=$(used_pct "$MAIN_DISK"); main_temp=$(disk "$MAIN_DISK" temp); cache_pct=$(used_pct "$CACHE_DISK")

    # --- problems: "title|subtitle|small line" ---
    local alerts=() warns=() seen=()   # seen: failed backups whose notification was already read
    while read -r name st err temp rot; do
        [ "$st" != "DISK_OK" ] && alerts+=("Disk problem|$name: ${st#DISK_}|CHECK MAIN > ARRAY DEVICES")
        [ "$err" != "0" ] && [ "$err" != "-" ] && alerts+=("Disk errors|$name: $err read/write errors|CHECK SMART")
        if [[ "$temp" =~ ^[0-9]+$ ]]; then
            local lim=$HDD_HOT; [ "$rot" = "0" ] && lim=$SSD_HOT
            [ "$temp" -ge "$lim" ] && warns+=("Running hot|$name at ${temp}C|LIMIT ${lim}C")
        fi
    done < <(disks_table)
    local ok_ts="" ev
    IFS='|' read -ra evs <<< "$BACKUP_EVENTS"
    for ev in "${evs[@]}"; do
        local last last_ok
        last=$(grep "|$ev|" "$STATE_DIR/backups.log" | sort -n | tail -1)
        last_ok=$(grep "|$ev|1$" "$STATE_DIR/backups.log" | sort -n | tail -1 | cut -d'|' -f1)
        if [ -n "$last" ] && [ "${last##*|}" = "0" ]; then
            local failed="Backup failed|${ev% Backup} - $(dow_hm "${last%%|*}")"
            # Black alert while the notification is unread; once read, a warning until the next good backup
            if notifications | grep -q "^${last%%|*}|$ev|.*|1$"; then alerts+=("$failed|CHECK THE BACKUP LOG")
            else seen+=("$failed|CLEARS AFTER THE NEXT GOOD BACKUP"); fi
        elif [ -n "$last_ok" ] && [ $(( t - last_ok )) -gt $(( BACKUP_MAX_DAYS * 86400 )) ]; then
            alerts+=("Backup overdue|$ev: last OK $(ago "$last_ok")|NO BACKUP IN $BACKUP_MAX_DAYS DAYS")
        fi
        if [ -n "$last_ok" ] && { [ -z "$ok_ts" ] || [ "$last_ok" -lt "$ok_ts" ]; }; then ok_ts=$last_ok; fi
    done
    while IFS='|' read -r nts nev nimp nsub ndesc nunread; do   # other unread alerts from Unraid itself
        [[ "|$BACKUP_EVENTS|" == *"|$nev|"* ]] && continue
        [ "$nimp" = "alert" ] && [ "$nunread" = 1 ] && alerts+=("Unraid alert|$nsub|$nev")
    done < <(notifications)
    [[ "$ctemp" =~ ^[0-9]+$ ]] && [ "$ctemp" -ge "$CPU_HOT" ] && warns+=("Running hot|CPU at ${ctemp}C|LIMIT ${CPU_HOT}C")
    [ -n "$cache_pct" ] && [ "$cache_pct" -ge "$FULL_PCT" ] && warns+=("Almost full|Cache ${cache_pct}% used|RUN THE MOVER?")
    [ -n "$main_pct" ] && [ "$main_pct" -ge "$FULL_PCT" ] && warns+=("Almost full|Main disk ${main_pct}% used|TIME FOR A BIGGER DISK")

    # --- backup in progress: the backup disk only spins for backups. It can stay awake for hours after
    #     one, so the backup is over once a result came in since it spun up, or after BACKUP_MAX_HOURS. ---
    local busy="" spin="$STATE_DIR/backup_spin"
    if [ "$(disk "$BACKUP_DISK" spundown)" = "0" ]; then
        local used; used=$(disk "$BACKUP_DISK" fsUsed)
        [ -f "$spin" ] || echo "$t $used" > "$spin"
        read -r s0 u0 < "$spin"
        local gb=$(( (used - u0) / 1048576 )); [ $gb -lt 0 ] && gb=0
        # it spun up somewhere in the INTERVAL before we noticed
        if ! awk -F'|' -v s=$(( s0 - INTERVAL )) '$1 >= s {f=1} END{exit !f}' "$STATE_DIR/backups.log" &&
           [ $(( t - s0 )) -lt $(( BACKUP_MAX_HOURS * 3600 )) ]; then
            busy="Backing up|Since $(hm "$s0")   +$gb GB|BACKUP DISK $(disk "$BACKUP_DISK" temp)C"
        fi
    else
        rm -f "$spin"
    fi

    # --- crashed recently? (set at startup when no goodbye was recorded) ---
    local hurt="" crash="$STATE_DIR/crashed"
    if [ -f "$crash" ]; then
        read -r cts dts < "$crash"
        if [ $(( t - dts )) -lt 43200 ]; then
            hurt="I fell over|Last seen $(hm "$cts")|UNCLEAN REBOOT - CHECK THE LOGS"
        else rm -f "$crash"; fi
    fi

    # --- Jellyfin: sessions that are playing something have a NowPlayingItem ---
    local streams=0 trans=0 json
    if [ -n "$JELLYFIN_URL" ] && [ -n "$JELLYFIN_API_KEY" ]; then
        json=$(curl -s -m 5 -H "Authorization: MediaBrowser Token=\"$JELLYFIN_API_KEY\"" "$JELLYFIN_URL/Sessions")
        streams=$(echo "$json" | grep -o '"NowPlayingItem"' | wc -l)
        trans=$(echo "$json" | grep -o '"PlayMethod": *"Transcode"' | wc -l)
    fi

    # --- weather: words for the small line, accessories for the pet ---
    local wtemp wcode wday wword="" acc=""
    read -r wtemp wcode wday <<< "$(weather)"
    if [ -n "$wcode" ]; then
        wword=$(weather_word "$wcode")
        case $wword in RAIN|STORM) acc=umbrella ;; esac
        { [ "$wword" = SNOW ] || [ "$wtemp" -le 0 ]; } && acc="${acc:+$acc,}frost"
        [ "$wword" = CLEAR ] && [ "$wday" = 1 ] && [ "$wtemp" -ge 18 ] && acc="${acc:+$acc,}shades"
    fi
    local outside=""; [ -n "$wtemp" ] && outside="   OUT ${wtemp}C $wword"
    local hour; hour=$(date -d "@$t" +%-H)

    # --- memories: age, upgrades, achievements, diary. Files in $STATE_DIR change at most once a day,
    #     except an upgrade or a new achievement. ---
    local today news="" hat=""; today=$(date -d "@$t" +%F)
    [ -f "$STATE_DIR/born" ] || echo "$t" > "$STATE_DIR/born"
    local age_days=$(( (t - $(cat "$STATE_DIR/born")) / 86400 ))
    [ $age_days -ge 365 ] && acc="${acc:+$acc,}glasses"   # a year together

    local ver; ver=$(sed -n 's/^version="\(.*\)"/\1/p' "$UNRAID_VERSION_FILE" 2>/dev/null)
    if [ -n "$ver" ]; then   # new hat for a week after each Unraid upgrade
        local old_ver="" vts=0
        [ -f "$STATE_DIR/version" ] && read -r old_ver vts < "$STATE_DIR/version"
        if [ -z "$old_ver" ]; then echo "$ver 0" > "$STATE_DIR/version"; vts=0   # first run is not an upgrade
        elif [ "$old_ver" != "$ver" ]; then echo "$ver $t" > "$STATE_DIR/version"; vts=$t; fi
        if [ "$vts" -gt 0 ] && [ $(( t - vts )) -lt 604800 ]; then
            hat=$(echo "$ver" | cut -d. -f1,2)
            [ $(( t - vts )) -lt 86400 ] && news="UPGRADED TO UNRAID $ver - NEW HAT!"
        fi
    fi

    local alog="$STATE_DIR/alerts.log"; touch "$alog"   # one line per day that had an alert
    [ ${#alerts[@]} -gt 0 ] && [ "$(tail -1 "$alog")" != "$today" ] && echo "$today" >> "$alog"
    local calm_days=$age_days
    [ -s "$alog" ] && calm_days=$(( (t - $(date -d "$(tail -1 "$alog")" +%s)) / 86400 ))

    local chist="$STATE_DIR/cache_history" cused; cused=$(disk "$CACHE_DISK" fsUsed)   # "date KB", last 30 days
    if [ -n "$cused" ] && [ "$(tail -1 "$chist" 2>/dev/null | cut -d' ' -f1)" != "$today" ]; then
        { cat "$chist" 2>/dev/null; echo "$today $cused"; } | tail -30 > "$chist.new" && mv "$chist.new" "$chist"
    fi

    local ach="$STATE_DIR/achievements.log" up_days nbackups; touch "$ach"   # ts|key|label, each earned once
    up_days=$(awk '{print int($1/86400)}' /proc/uptime 2>/dev/null)
    nbackups=$(grep -c '|1$' "$STATE_DIR/backups.log")
    earn() { grep -q "|$1|" "$ach" || echo "$t|$1|$2" >> "$ach"; }
    for n in 30 100 365; do [ "${up_days:-0}" -ge $n ] && earn "up$n" "$n DAYS UP"; done
    for n in 10 52 100; do [ "$nbackups" -ge $n ] && earn "backups$n" "$n GOOD BACKUPS"; done
    for n in 30 100; do [ "$calm_days" -ge $n ] && earn "calm$n" "$n DAYS WITHOUT AN ALERT"; done
    local newest; newest=$(sort -s -n -t"|" -k1,1 "$ach" | tail -1)   # same second: last earned wins
    if [ -n "$newest" ] && [ $(( t - ${newest%%|*} )) -lt 86400 ]; then   # wear the medal for a day
        acc="${acc:+$acc,}medal"; news="ACHIEVEMENT: ${newest##*|}!"
    fi

    local diary=""   # Sunday evening: the week in one line
    if [ "$(date -d "@$t" +%u)" = 7 ] && [ "$hour" -ge 18 ]; then
        local week_ago wb ws c0 gb
        week_ago=$(date -d "@$(( t - 604800 ))" +%F)
        wb=$(awk -F'|' -v s=$(( t - 604800 )) '$1 >= s && $3 == 1' "$STATE_DIR/backups.log" | wc -l)
        ws=$(awk -v s="$week_ago" '$1 > s' "$alog" | wc -l)
        c0=$(awk -v s="$week_ago" '$1 >= s {print $2; exit}' "$chist")
        diary="$wb BACKUP$([ "$wb" = 1 ] || echo S)   $ws SCARE$([ "$ws" = 1 ] || echo S)"
        if [ -n "$c0" ] && [ -n "$cused" ]; then
            gb=$(( (cused - c0) / 1048576 )); [ $gb -ge 0 ] && gb="+$gb"
            diary="$diary   CACHE $gb GB"
        fi
    fi

    # --- something to do when all is good: a new random activity every 15 minutes, never the same twice
    #     in a row. "top" ones need the space above the head (no hat, umbrella or snow cap), "clear" ones a
    #     clear sky when there is weather. ---
    local acts=(   # name|caption|from hour|to hour|needs     (from > to wraps past midnight)
        "coffee|Coffee break|7|11|"        "snack|Snack time|11|18|"         "reading|Reading the logs|0|24|"
        "music|Vibing|0|24|top"            "juggle|Juggling bits|9|22|top"   "workout|Lifting bytes|9|21|top"
        "plant|Growing a plant|8|20|"      "stars|Counting stars|20|1|top clear"
        "wink|Looking sharp|0|24|"         "|All good|0|24|"
    )
    local a name cap from to needs fits=() act="" aslot="" last=""
    for a in "${acts[@]}"; do
        IFS='|' read -r name cap from to needs <<< "$a"
        if [ "$from" -lt "$to" ]; then [ "$hour" -ge "$from" ] && [ "$hour" -lt "$to" ] || continue
        else [ "$hour" -ge "$from" ] || [ "$hour" -lt "$to" ] || continue; fi
        [[ $needs == *top* ]] && { [ -n "$hat" ] || [[ $acc =~ umbrella|frost ]]; } && continue
        [[ $needs == *clear* ]] && [ -n "$wcode" ] && [ "$wword" != CLEAR ] && continue
        fits+=("$name|$cap")
    done
    [ -f "$STATE_DIR/activity" ] && IFS=' ' read -r aslot last < "$STATE_DIR/activity"
    for a in "${fits[@]}"; do [ "$aslot" = $(( t / 900 )) ] && [ "$a" = "$last" ] && act=$a; done   # still its turn
    if [ -z "$act" ]; then
        local others=(); for a in "${fits[@]}"; do [ "$a" != "$last" ] && others+=("$a"); done
        RANDOM=$t   # seeded by the time, so tests are repeatable
        act=${others[RANDOM % ${#others[@]}]}
        echo "$(( t / 900 )) $act" > "$STATE_DIR/activity"
    fi

    # --- pick one state, most important first ---
    local mood dark=0 line doing=""
    local backups="No backup seen yet"; [ -n "$ok_ts" ] && backups="Backups OK, $(ago "$ok_ts")"
    local main=""
    [ -n "$main_pct" ] && main="MAIN ${main_pct}% ${main_temp}C"
    [ -n "$main_pct" ] && [ "$main_temp" = "*" ] && main="MAIN ${main_pct}% ASLEEP"
    [ -z "$main" ] && outside=${outside#   }
    if [ "$1" = goodbye ]; then mood=wave; line="See you soon|Shut down at $(hm "$t")|CLEAN SHUTDOWN - BACK WHEN THE ARRAY STARTS"
    elif [ ${#alerts[@]} -gt 0 ]; then
        mood=panic; dark=1; line=${alerts[0]}
        [ ${#alerts[@]} -gt 1 ] && line="${line}   +$(( ${#alerts[@]} - 1 )) MORE"
    elif [ -n "$hurt" ]; then mood=hurt; line=$hurt
    elif [ ${#warns[@]} -gt 0 ]; then mood=warn; line=${warns[0]}
        [ ${#warns[@]} -gt 1 ] && line="${line}   +$(( ${#warns[@]} - 1 )) MORE"
    elif [ -n "$busy" ]; then mood=busy; line=$busy
    elif [ "$streams" -gt 0 ]; then mood=popcorn
        line="Movie night|$streams watching on Jellyfin|$trans TRANSCODING$outside"
        if [ ${#seen[@]} -gt 0 ]; then   # a read backup warning steps aside, but stays on the small line
            local what=${seen[0]#*|}; what=${what%% - *}
            line="Movie night|$streams watching on Jellyfin|$trans TRANSCODING   ALSO: ${what^^} BACKUP FAILED"
        fi
    elif [ ${#seen[@]} -gt 0 ]; then mood=warn; line=${seen[0]}
        [ ${#seen[@]} -gt 1 ] && line="${line}   +$(( ${#seen[@]} - 1 )) MORE"
    elif [ "$hour" -ge "$NIGHT_START" ] && [ "$hour" -lt "$NIGHT_END" ]; then
        mood=sleep; line="Sleeping|Until $NIGHT_END:00 - all good|$backups"
    elif [ -n "$news" ]; then mood=happy; line="All good|$backups|$news"
    elif [ -n "$diary" ]; then mood=happy; line="All good|Dear diary, this week:|$diary"
    else mood=happy; line="${act#*|}|$backups|$main$outside"; doing=${act%%|*}; fi

    IFS='|' read -r t1 t2 t3 <<< "$line"
    { echo "MOOD=$mood"; echo "DARK=$dark"; echo "T1=$t1"; echo "T2=$t2"; echo "T3=$t3"
      echo "C1=CPU|${cpu:---}%"; echo "C2=CPU TEMP|${ctemp:---}C"; echo "C3=RAM|${ram:---}%"; echo "C4=CACHE|${cache_pct:---}%"
      echo "UP=${up:---}"; echo "APPS=${apps:---}"; echo "STREAK=$(streak)"; echo "ACC=$acc"; echo "HAT=$hat"; echo "DO=$doing"; echo "TIME=$(hm "$t")"
    } | LC_ALL=C tr -cd '\n\40-\176'   # the display fonts are plain ASCII
}

send() { curl -s -m 15 -H 'Content-Type: text/plain' --data-binary @- "http://$ESP32_IP/stats" > /dev/null; }

case "$1" in
    dry-run)
        tmp=$(mktemp -d); [ -d "$STATE_DIR" ] && cp -r "$STATE_DIR"/. "$tmp"/; STATE_DIR=$tmp
        build loop; rm -rf "$tmp" ;;
    goodbye)
        mkdir -p "$STATE_DIR"; touch "$STATE_DIR/clean"; build goodbye | send ;;
    *)
        mkdir -p "$STATE_DIR"
        # Fresh boot without a goodbye from the last shutdown = it crashed. Remember when it was last seen.
        if [ "$(cut -d. -f1 /proc/uptime)" -lt 1800 ] && [ -f "$STATE_DIR/heartbeat" ] && [ ! -f "$STATE_DIR/clean" ]; then
            echo "$(cat "$STATE_DIR/heartbeat") $(now)" > "$STATE_DIR/crashed"
        fi
        rm -f "$STATE_DIR/clean"
        # Only one copy may run: stop the previous one (User Scripts' "Abort Script" leaves it running)
        old=$(cat "$STATE_DIR/pid" 2>/dev/null)
        [ -n "$old" ] && [ "$old" != $$ ] && grep -qa script.sh "/proc/$old/cmdline" 2>/dev/null && kill "$old"
        echo $$ > "$STATE_DIR/pid"
        while true; do
            build loop | send
            now > "$STATE_DIR/heartbeat"
            sleep "$INTERVAL"
        done ;;
esac
