# Unraid-Lilygo-T5-Display-Dashboard (E-Paper Server Pet)

A 2.13" e-paper screen (LilyGo T5, ESP32) that shows how an Unraid server is doing through a little
server-shaped pet. Its face and the top half of the screen change with what's happening; four numbers
(CPU, CPU temp, RAM, cache) and a footer (uptime, weekly backup streak, running containers, time) stay put.

| State | When | Looks like |
|---|---|---|
| All good | nothing to report | smiling and up to something (below); weather on the small line |
| Alert | failed or overdue backup, disk error, unread Unraid alert | top turns black, X eyes |
| Warning | disk or CPU hot, cache or main disk almost full | flat mouth, sweat drop |
| Backing up | the backup disk is spinning, until a backup result arrives (3 h at most) | focused eyes, GB copied so far |
| Movie night | someone is streaming from Jellyfin | popcorn |
| Sleeping | 1:00-7:00 with nothing else to show | eyes closed, no refreshes |
| Crashed | first 12 h after a reboot without a clean shutdown | bandage, when it was last seen |
| Goodbye | clean shutdown | waving |
| No data | nothing received for 15 min (decided by the board) | faded pet, numbers struck out |

When all is good it keeps itself busy: every 15 minutes it picks something new to do, and acts it out in a
little animation each time an update arrives. Coffee in the morning, a snack in the afternoon, stars on clear
evenings; any time it may read the logs, listen to music, juggle bits, lift weights, grow a plant or wink at you.
Sometimes it just sits there, all good.

In the other states it blinks when an update arrives. Whatever it's doing, it wears an umbrella when it rains
outside, sunglasses on warm sunny days and a snow cap when it's freezing.

It also remembers. After a year together it wears glasses; after an Unraid upgrade, a top hat with the
new version for a week. Milestones (30/100/365 days up, 10/52/100 good backups, 30/100 days without an
alert) earn a medal for a day, and on Sunday evenings the small line becomes a diary of the week:
backups, scares and how much the cache grew.

## How it works

`script.sh` runs on Unraid every 5 minutes, decides what to show and POSTs it to the board as plain text,
one `KEY=value` per line. The board only draws, so new states need a script change, not a reflash.

```
MOOD=happy            happy | warn | panic | busy | sleep | hurt | popcorn | wave
DARK=0                1 = black top (alerts)
T1=All good           title, subtitle, small line (shrunk or cut to fit)
T2=Backups OK, 8h ago
T3=MAIN 54% 39C   OUT 12C CLOUDY
C1=CPU|23%            the four numbers: label|value
C2=CPU TEMP|47C
C3=RAM|38%
C4=CACHE|53%
UP=16D 4H
APPS=14/16
STREAK=11101111       last 8 weeks of backups, oldest first: 1 ok, 0 failed, - none
ACC=umbrella          umbrella, frost, shades, glasses, medal
HAT=7.4               top hat with this text (after an Unraid upgrade)
DO=coffee             idle activity: coffee, reading, music, juggle, workout, plant, snack, stars, wink
TIME=14:05
```

## Setup

**Board** (Arduino IDE or `arduino-cli`, board "ESP32 Dev Module", libraries GxEPD2 and Adafruit GFX):

1. Copy `config.example.h` to `config.h` and fill in WiFi, the board's IP and an OTA password. `config.h` is not committed.
2. Upload once over USB. After that, new firmware can go over WiFi:
   `arduino-cli upload --fqbn esp32:esp32:esp32 --port <board-ip> --upload-field password=<ota password> .`

**Unraid** (User Scripts plugin):

1. Put `script.sh` in `/boot/config/plugins/epaper-dashboard/` and copy `epaper.cfg.example` next to it as
   `epaper.cfg` (disks, backup notification names, optional Jellyfin API key and coordinates for the weather).
   Backups are followed through Unraid notifications: a warning or alert from a backup job is a failure, and
   a success has to say so ("successful", "done", "completed"). The Appdata Backup plugin only notifies on
   errors by default: turn on its success notification, or a failure stays on screen after a good backup.
2. Check what it would send: `bash /boot/config/plugins/epaper-dashboard/script.sh dry-run`
3. Add two user scripts that just call it (the flash drive can't run files directly, hence `bash`):
   - **epaper-dashboard**, schedule **At Startup of Array**:
     `bash /boot/config/plugins/epaper-dashboard/script.sh`
   - **epaper-goodbye**, schedule **At Stopping of Array**:
     `bash /boot/config/plugins/epaper-dashboard/script.sh goodbye`

   The goodbye is how it tells a clean shutdown from a crash. After updating the script or the config,
   just click "Run in Background" again: a new copy stops the previous one by itself.

## Preview on a PC

`render_dashboard.py` draws the screen pixel for pixel with the same fonts and drawing rules as the board:

```
bash script.sh dry-run > payload.txt
python render_dashboard.py payload.txt preview.png
```

Keep its `drawScreen()` in sync with the sketch. Tests: `bash tests/test_script.sh` and `python tests/test_render.py`.
