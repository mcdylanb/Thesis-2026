# Wireless capture runbook

Step-by-step, from a powered-off MP700 to a verified Capture over the wireless
chain:

```
Anchor A1..A4 ──ESP-NOW (ch 11)──▶ Relay ──WiFi UDP──▶ MP700 ──▶ Gateway laptop (make listen)
```

Do the steps in order. Each step ends in a **✅ Checkpoint**. Don't move on
until it passes: every later hop depends on the earlier ones, and a failure
further down the chain usually looks the same as silence. If a checkpoint
fails, go to [Troubleshooting](#troubleshooting).

Terms (Anchor, Relay, Gateway, Trial network, Capture, Beacon) are defined in
[`CONTEXT.md`](../CONTEXT.md).

## 0. What to bring

- TP-Link MP700 pocket WiFi + charger (the trial network)
- Relay ESP32 and 1–4 Anchor ESP32s, labelled `A1`..`A4`, plus a note of
  which board is the Relay
- USB **data** cables (charge-only cables flash nothing), power banks for the
  Anchors
- The Gateway laptop
- A target that transmits: a phone (see step 7) or a Beacon ESP32

## 1. Laptop, one time

1. Install the tools in the root [`README.md`](../README.md#tool-install)
   (`uv`, `make`, Arduino IDE + **esp32 by Espressif Systems** 3.x).
2. `make setup`, then `make test`. All tests must pass.
3. Arduino IDE: **Tools → Board → ESP32 Dev Module**, **Upload Speed 115200**.
   921600 fails on the team's CH340 boards.
4. Plug in one ESP32. A serial port must appear (`/dev/cu.usbserial-*` on
   macOS, `COMx` on Windows). If none appears, install the CH340 or CP2102
   driver, or swap the cable.

✅ **Checkpoint:** `make test` passes and the board shows up as a port.

## 2. Set up the MP700 (trial network)

Power it on and join its WiFi from the laptop. Open the admin page at
`http://192.168.0.1`. Settings are under the wireless / advanced sections;
menu names vary by firmware version.

| Setting | Value | Why |
|---|---|---|
| 2.4 GHz band | **On** (5 GHz may stay on, but the Relay only joins 2.4 GHz) | ESP32 is 2.4 GHz only |
| 2.4 GHz channel | **11, fixed. Not Auto** | Anchors sniff and send ESP-NOW on a hard-coded `WIFI_CHANNEL 11`; the Relay follows the MP700's channel |
| Channel width | 20 MHz, if offered | Matches the Anchors (`WIFI_SECOND_CHAN_NONE`) |
| SSID / password | `TP-Link_40F1` / as in `relay.ino` | Must match `WIFI_SSID` / `WIFI_PASSWORD` |
| AP isolation / client isolation | **Off**, if the option exists | When on, the Relay's UDP can't reach the laptop. This failure is silent |
| DHCP pool | Must **not** hand out `192.168.0.197`, or reserve .197 for the laptop | The laptop uses that address statically |

Write down the MP700's 2.4 GHz MAC. It belongs in the Anchors' `ignore_macs`
(currently `8c:90:2d:19:40:f1`).

✅ **Checkpoint:** a phone WiFi-analyzer app shows `TP-Link_40F1` on
**channel 11**.

## 3. Put the laptop on the trial network

1. Join `TP-Link_40F1`.
2. Set IPv4 manually to `192.168.0.197`, mask `255.255.255.0`, router
   `192.168.0.1`.
   - macOS: System Settings → Wi-Fi → (i) Details → TCP/IP → Configure IPv4:
     Manually.
   - Windows: Settings → Network → Wi-Fi → `TP-Link_40F1` properties → IP
     assignment → Edit → Manual.
3. **Disconnect any VPN.** A work VPN can capture the 192.168.0.0/24 route.
   Unplug Ethernet or other networks that also use 192.168.0.x.
4. Firewall:
   - macOS: allow incoming connections for Python when prompted. If you
     declined earlier, fix it in System Settings → Network → Firewall →
     Options.
   - Windows: set the network profile to **Private** and allow Python on
     Private networks. Windows blocks inbound UDP on Public networks.

✅ **Checkpoint:**
- `ping 192.168.0.1` replies.
- `ipconfig getifaddr en0` (macOS) or `ipconfig` (Windows) shows
  `192.168.0.197`.

## 4. Flash the Relay

1. Open `firmware/relay/relay.ino`. Check its CONFIG block: `WIFI_SSID`,
   `WIFI_PASSWORD`, `GATEWAY_IP "192.168.0.197"`, `GATEWAY_PORT 5555`.
2. Upload. If `Connecting...` stalls, hold **BOOT**. Copy the `MAC: xx:xx:…`
   line from the upload log. That is the Relay's MAC, needed in step 6.
3. Open Serial Monitor at **115200** and press **EN/RST**. Expected:

   ```
   INFO,relay_mac=3C:8A:1F:9A:66:C8
   INFO,wifi_connecting,ssid=TP-Link_40F1,status=…     (a few, once a second)
   INFO,wifi_connected,ip=192.168.0.x,channel=11,gateway=192.168.0.197:5555
   HEARTBEAT,2000,rx=0,ch=11,wifi=1                     (every 2 s)
   ```

4. **Close the Serial Monitor.** A port can only be held by one program, and
   the Relay can stay on USB power.

✅ **Checkpoint:** `wifi_connected` appears and `channel=11`. Any other
channel means the MP700 isn't fixed to 11, and ESP-NOW from the Anchors will
never arrive.

## 5. Check Relay → laptop **before** adding Anchors

```sh
make listen              # Windows: uv run python scripts/relay_udp_listener.py --outdir data
```

A status line prints every 5 s, even when nothing arrives:

```
[relay_udp_listener] lines=0 heartbeats=3 skipped=0 last_sender=192.168.0.x
```

✅ **Checkpoint:** `heartbeats` climbs by about 2–3 every 5 s, and
`last_sender` is the Relay's IP. `lines=0` is expected because no Anchors
are running yet.

❌ **`heartbeats=0`, `last_sender=none yet`:** the Relay's packets don't
reach this laptop. Fix this before going further. See
[Listener silent](#listener-silent-lines0-heartbeats0).

Leave `make listen` running from here on.

## 6. Flash each Anchor

1. Open `firmware/anchor_arduino_wireless/anchor_arduino_wireless.ino`. Edit
   the CONFIG block:
   - `ANCHOR_ID`: `"A1"`..`"A4"`, a different value per board.
   - `WIFI_CHANNEL`: `11`, the same as the Relay's `channel=` in step 4.
   - `relay_mac`: the Relay MAC from step 4, as hex bytes. For
     `3c:8a:1f:9a:66:c8`, write
     `{0x3c, 0x8a, 0x1f, 0x9a, 0x66, 0xc8}`.
   - `ignore_macs`: the MP700's MAC from step 2.
2. Upload, then Serial Monitor at 115200 and press **EN/RST**. Expected:

   ```
   INFO,A1,channel=11,esp_now_mode=ready,anchor_mac=…,relay_mac=3c:8a:1f:9a:66:c8
   STATUS,A1,csi=0,sent_ok=0,sent_fail=0,dropped=0,hdr_miss=0,ch=11      (every 5 s)
   ```

   Any `ERROR,…` line means setup failed. Read it before going on.
3. Check that `relay_mac` in the banner matches step 4 exactly.

✅ **Checkpoint:** the banner shows the right `relay_mac` and `ch=11`, with no
`ERROR` lines. `csi=0` is normal here. The Anchor drops the Relay's and the
MP700's own frames, so with no target transmitting there is nothing to
forward. **This is why the listener can show `lines=0` even when everything
works.**

## 7. Start a target

The Anchors only forward frames from transmitters that aren't on the ignore
list. Something has to be transmitting on channel 11:

- **Beacon ESP32:** power it and confirm it is set to channel 11.
- **Phone (cross-device Trial, ADR-0003):** see [7a](#7a-phone-as-the-target).

### 7a. Phone as the target

**Don't join the phone to `TP-Link_40F1`.** The trial network is the mesh's
own infrastructure. Under the thesis's cooperation rule (methodology,
"Cooperation status logic"), a device paired with it counts as cooperative.
The target has to stay non-cooperative, so it uses **its own network**.

A phone that isn't connected to anything can't be the target. It only sends
probe requests, which use the 802.11b format (no CSI) and a MAC that changes
every burst. They give no CSI Records and nothing to follow.

1. **The phone's network:** a travel router, or a second phone's hotspot.
   - 2.4 GHz, **channel 11, fixed**, 20 MHz. Most phone hotspots can't choose
     the channel. Check with a Wi-Fi analyzer app, and use a travel router if
     it isn't 11.
   - Write down its 2.4 GHz MAC and add it to the Anchors' `ignore_macs`, as
     for the MP700. Otherwise its frames to the phone take up ESP-NOW
     airtime. Never add the phone's MAC.
2. **The phone:** join that network on 2.4 GHz, not 5 GHz. A phone on 5 GHz
   is invisible.
   - The private / randomized MAC can stay on. It stays the same on one
     network. Read the phone's MAC and IP from the router's client list.
   - Screen on, plugged in, Low Power Mode / Wi-Fi power saving off.
     Otherwise power save makes the traffic bursty.
3. **Traffic.** The laptop is already on `TP-Link_40F1` for `make listen`, so
   it reaches the phone's router another way: an **Ethernet cable** to the
   router, or a **USB Wi-Fi adapter**. Then:
   ```
   make phone-ping IP=<phone-ip>        # win: uv run python scripts/phone_pinger.py <phone-ip>
   ```
   Every 5 s it prints the reply share and rate. Aim for about 20/s with
   replies near 100 %. A low rate or a climbing `skipped` count means the
   phone is dozing or the IP is wrong.
   - No second link? Have the phone stream video through the router instead.
     The router needs internet for that, and the rate is less steady.
4. **Gateway:**
   - Put the phone's MAC under `phone:` in the layout the session uses
     (`layouts/techhub_tiles_5x5.yaml` since 2026-12-02;
     `layouts/techhub_trial_4p8.yaml` before).
   - Live check: `uv run python -m gateway.check_point --data data --beacon <phone-mac>`.
   - Save, import and score at the Test positions as in
     [10b](#10b-test-positions-and-scoring-5-x-5-tile-layout). Always pass
     `--layout`: without it `session_import` reads `techhub_default.yaml`,
     whose phone MAC is a placeholder, and finds no Records.

✅ **Checkpoint:** all three hops move together:

| Where | What climbs |
|---|---|
| Anchor Serial Monitor | `csi` and `sent_ok`; `sent_fail` stays ~0 |
| Relay heartbeat (in `make listen` it shows as a climbing `heartbeats`) | `rx` (visible on the Relay's Serial Monitor if it's open) |
| `make listen` | prints `new anchor A1 -> data/A1_<ts>.csv`, then `lines` climbs |

Close each Anchor's Serial Monitor once it checks out.

## 8. Verify the Capture

```sh
make dashboard ANCHOR=A1      # live CSI heatmap, RSSI trace, frames per source MAC
```

Which MACs did the Anchor hear?

```sh
tail -n +2 data/A1_*.csv | awk -F'"' '{print $2}' | cut -d, -f4 | sort | uniq -c | sort -rn
```

✅ **Checkpoint:** the target's MAC dominates. The Relay's and the MP700's
MACs are absent, because the firmware filter drops them.

## 9. Scale to all four Anchors

Repeat step 6 for each board with its own `ANCHOR_ID`. Place them, power
them from power banks, and restart `make listen` so all files share one
session timestamp.

✅ **Checkpoint:** `make listen` prints `new anchor A1`..`A4`, and
`data/A1_<ts>.csv`..`data/A4_<ts>.csv` all grow. The Anchor nearest the
target should have the strongest RSSI.

## 10. Check each Reference point while it records

**Guided Calibration session.** `make wizard` (Windows:
`uv run --extra scout --extra wizard python -m gateway.wizard`) ->
"New Calibration session" (for example `calibration_20261210` under
`data/recapture/`) does every step below for you: for each Reference point
it shows where the mark is (its neighbouring marks and a floor map), starts
a fresh listener, shows the live verdict, stops at `GOOD` and saves the
point once. "Run the radio map report" imports the saved points and runs
`gateway.calibration_report`; every point under 30 sufficient windows is
offered for recording again while the set-up is still standing. "Use this
Calibration for Test sessions" then makes it the Radio map that Test
sessions score against (record those on the same channel). The accepted
2 Dec Calibration (`data/recapture/calibration`) opens read-only: it can be
reported on and chosen, never recorded into.

During a Calibration session, start a fresh `make listen` for every point
(so each point has its own session timestamp), then, in a second terminal:

```sh
make check-point         # Windows: uv run python -m gateway.check_point --data data
```

Every 3 s it shows each Anchor's Beacon signal over the last 30 s and a
verdict for the point (layout: `layouts/techhub_tiles_5x5.yaml` by default; pass
`--layout` for another):

| Verdict | Meaning | Do |
|---|---|---|
| `KEEP RECORDING` | 3+ Anchors strong, recording not yet 4:30 | wait |
| `GOOD` | 3+ Anchors strong, 4:30 recorded, 30+ sufficient windows | stop `make listen`, move to the next point |
| `WEAK` | fewer than 3 Anchors above -80 dBm in most windows | check the weak Anchors (power, antenna, line of sight, nobody standing between); if it stays weak, finish the point anyway and write it in the field notes |
| `NO BEACON` | no Beacon Records | Beacon on? `make listen` receiving? |

An Anchor is `strong` when it hears the Beacon above -80 dBm in more than
half of the windows; the Sniper needs 3. Stand away from the Beacon while
it records: a body between it and an Anchor costs several dB.

**Save the point** as soon as it ends `GOOD`: Ctrl-C `make listen`, then

```sh
make save-point POINT=R01          # Windows: uv run python -m gateway.save_point R01 --session data/recapture/calibration
```

It copies that point's four Captures (the newest `make listen` session in
`data/`) to `data/recapture/calibration/R01/` and adds a row to that folder's
`points_log.csv`. The folder is named after the point, so the import
(`make import-session SESSION_SRC=data/recapture/calibration`) reads it
without any renaming.

- Add a field note: `NOTE="A2 weak, person walked by"`.
- A re-recorded point: `REPLACE=1`. The old recording moves to `_superseded/`.
- Test-position day: `SAVE_SESSION=data/recapture/test POINT=P3`.
- A typo such as `R1` is refused, and so is an existing point without
  `REPLACE=1`. It warns if fewer than four Anchors recorded.
- It refuses a recording already saved as another point (`make listen` not
  restarted), and less than 4:30 of Beacon data (`FORCE=1` saves it marked
  `SHORT`).

Before the first point of a session, `make clean-session` (dry run) and
`make clean-session CONFIRM=1` move old captures and the previous session's
folders to `data/_archive/<time>/`. Nothing is deleted.

Replay a recorded point (one verdict over its whole kept recording):
`uv run python -m gateway.check_point --data out/techhub/calibration/p56 --layout layouts/techhub_default.yaml --once --span 0`.

✅ **Checkpoint:** the first two pilot points (R01, R03) end `GOOD` before
the rest of the session is recorded (#53).

### 10b. Test positions and scoring (5 x 5-tile layout)

**Guided Test session (Beacon).** Instead of typing the steps below, run

```sh
make wizard          # Windows: uv run --extra scout --extra wizard python -m gateway.wizard
```

and pick a session folder (for example `test_beacon2` under
`data/recapture/`). The menu moves with the arrow keys and offers the next
step first: instructions, pre-flight checks (laptop IP, TP-Link, Relay
heartbeats, layout MAC), then for each Test position a fresh listener, the
live `check_point` verdict and a save at `GOOD`, then import + score (only
the positions saved so far, both stability gates) and a results table next
to the error of guessing the middle. It prints the equivalent command for
everything it runs. `make status` (`uv run python -m gateway.wizard status`)
prints where a session stands and the commands for the next step without
the menu. Sessions that need `AT=` (saved under one name, recorded on
another mark) are still imported by hand as below.

The 2026-12-02 Calibration session was recorded on 5 x 5 tiles
(`layouts/techhub_tiles_5x5.yaml`, now `save-point`'s default). Its Test
positions are the centres of the four corner tiles inside the Anchor square:

| Test position | x, y (m) | Tile |
|---|---|---|
| P1 | 0.9, 0.9 | inside, next to A4 |
| P2 | 2.1, 0.9 | inside, next to A3 |
| P3 | 0.9, 2.1 | inside, next to A1 |
| P4 | 2.1, 2.1 | inside, next to A2 |

Record each one like a Reference point (fresh `make listen`, wait for
`GOOD`), then save it to the test folder:

```sh
make save-point SAVE_SESSION=data/recapture/test POINT=P1
```

Import both sessions into one folder and score k-NN, Scout and the proposed
system:

```sh
make import-session SESSION_SRC=data/recapture/calibration LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_tiles
make import-session KIND=test SESSION_SRC=data/recapture/test LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_tiles
make eval-real REAL=out/recapture_tiles LAYOUT=layouts/techhub_tiles_5x5.yaml
make eval-real REAL=out/recapture_tiles LAYOUT=layouts/techhub_tiles_5x5.yaml MIN_STABILITY=0   # Sniper without the stability gate
```

Results go to `out/recapture_tiles/eval/` (with `MIN_STABILITY=0`:
`out/recapture_tiles/eval_gate0/`, so the two runs no longer overwrite each other).

A Trial saved under one name but recorded on another point's mark: pass
`AT="P1=R04 P2=R13"` to `import-session`. It keeps the folder name and
scores against the mark. The 2026-12-02 Beacon Trials need this; the
mapping is in `data/recapture/test/README.md`. On Windows, run the `uv run`
line each target prints.

**Phone (cross-device Trial):** put the phone's real Wi-Fi MAC in the
layout's `devices.phone.mac` first (the value there is a placeholder). Then
save to its own folder and import with `DEVICE=phone`:

```sh
make save-point SAVE_SESSION=data/recapture/test_phone POINT=P1
make import-session KIND=test DEVICE=phone SESSION_SRC=data/recapture/test_phone LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_phone
cp -r out/recapture_tiles/calibration out/recapture_phone/
make eval-real REAL=out/recapture_phone LAYOUT=layouts/techhub_tiles_5x5.yaml
```

`make check-point` and `save-point`'s 4:30 guard watch the Beacon's MAC.
For the phone, check live with
`uv run python -m gateway.check_point --data data --beacon <phone-mac>`, and
pass `FORCE=1` to `save-point` once it shows `GOOD`.

## 11. After the trial

1. Ctrl-C `make listen`. Files are closed on exit.
2. Copy `data/` somewhere safe (it is git-ignored). Zip the session folder
   (`data/recapture/calibration/`) and upload it the same day.
3. Write a journal entry (`journal/YYYYMMDD.md`, format in
   [`journal/README.md`](../journal/README.md)). Include the board MACs,
   channel, layout, and anything that broke.

## Troubleshooting

Find the first hop that doesn't behave. Everything after it will look dead
too.

### Listener silent (`lines=0`, `heartbeats=0`)

Nothing reaches the laptop's UDP socket. Go down this list in order:

1. **Is the Relay connected?** Open its Serial Monitor.
   - Stuck on `wifi_connecting`: see
     [Relay stuck connecting](#relay-stuck-on-wifi_connecting).
   - Connected: it prints `HEARTBEAT` lines.
2. **Is the laptop really at `192.168.0.197`?** Check with
   `ipconfig getifaddr en0`. DHCP may have given it another address, or
   another device may already hold .197.
3. **Is a VPN on?** Disconnect it.
4. **Firewall:** macOS, allow Python. Windows, use a Private profile and
   allow Python.
5. **AP/client isolation on the MP700:** turn it off.
6. **Wrong port or listener:** the Relay sends to `GATEWAY_PORT` (5555), and
   `make listen` binds 5555. Only one listener can hold the port.
7. **Independent check:** stop `make listen` and run `nc -ul 5555`.
   `HEARTBEAT` lines should scroll. If they appear here but not in the
   listener, something else is holding the port.

### Heartbeats arrive but `lines=0`

The Relay → laptop link works. The problem is upstream:

| Anchor `STATUS` shows | Meaning | Fix |
|---|---|---|
| `csi=0` | Nothing transmitting on ch 11 that isn't on the ignore list | Start a target (step 7). Check the target is on the MP700, which is on ch 11 |
| `csi` climbs, `sent_fail` climbs, `sent_ok=0` | The Relay isn't acking | `relay_mac` ≠ the Relay's MAC, or the Relay's `channel` ≠ `WIFI_CHANNEL`. Compare the banner with step 4 |
| `csi` and `sent_ok` climb, but the Relay's `rx` stays 0 | The Relay drops every record because its `esp_now_csi_t` size differs from the Anchor's (ESP-NOW still acks them, and `rx` only counts records of the right size). Or frames are acked by some other device with that MAC, or the Relay rebooted | Reflash the Relay and every Anchor from the same commit. Re-read `relay_mac` from the Relay's boot banner. Power-cycle the Relay |
| Relay `rx` climbs, `lines` stays 0 | Records reach the Relay, but the listener doesn't keep their lines. (A size mismatch can't cause this: it keeps `rx` at 0, see the row above) | Check that the Relay's serial monitor prints `CSI,…` lines. If `skipped` climbs in the listener output, the lines arrive without a `CSI,` prefix or an anchor id |
| `hdr_miss` climbs at the same rate as `csi` | No CSI Record matched a sniffed 802.11 header, so `frame_control`/`frame_seq`/`retry` read unknown | Data is still usable; only those three fields are missing. See "Wireless CSI line" in `firmware/README.md` |
| `dropped` climbs | Anchor queue full: more traffic than ESP-NOW can carry | Expected on a very busy channel. Reduce traffic or filter to the target |
| No `STATUS` line at all | Old Anchor firmware, or the board crashed | Reflash. Watch for a reboot loop on the Serial Monitor |

### Relay stuck on `wifi_connecting`

- `status=1` (no SSID available): the MP700 is off, out of range, or 2.4 GHz
  is disabled, or `WIFI_SSID` has a typo.
- `status=4` (connect failed) or `status=6` (disconnected): usually a wrong
  `WIFI_PASSWORD`.
- MP700 client limit reached: disconnect a device.

### Relay reports `channel` ≠ 11

The MP700 isn't fixed to channel 11, or it reverted to Auto after a reset.
Fix it in step 2. Alternatively, set every Anchor's `WIFI_CHANNEL` to match,
but then the target must be on that channel too.

### Capture holds only the Relay's or the MP700's MAC

The Anchor is running firmware older than the ignore filter, or `relay_mac`
or `ignore_macs` don't match the real MACs. Reflash with the right values.

### Garbled Serial Monitor or flash fails at `Unable to verify flash chip connection`

The baud is 921600. Use 115200 for both Upload Speed and the Serial Monitor.
