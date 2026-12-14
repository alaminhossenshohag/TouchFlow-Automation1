# TouchFlow Automation

Native Android (Kotlin) app that **records your real screen touches and replays them** using Magisk root.
It reads raw kernel input events from the touchscreen (`/dev/input/eventX`), stores them locally, and writes them back to the same device node to replay them with the original coordinates, order and timing.

> **Status — please read.** The source was written and statically checked (see *Testing status*), but it has
> **not been compiled or run on a phone yet**. Treat the first GitHub Actions build as the first compile, and the
> first run on your device as the first real test. Raw input injection is kernel/device dependent; the app
> tests it for your touchscreen and tells you if it is blocked. It does **not** claim to work everywhere.

## Requirements
Android 8.0+ (minSdk 26, target 33), Magisk root (`su`), overlay permission. No Termux. No internet permission.

## Build the APK with GitHub Actions
1. Create a new GitHub repository and push this folder to it (the folder that contains `settings.gradle.kts`):
   ```
   git init && git add . && git commit -m "TouchFlow"
   git branch -M main
   git remote add origin https://github.com/<you>/<repo>.git
   git push -u origin main
   ```
2. Open the repo → **Actions** tab → **Build TouchFlow APK**. A push to `main` starts it automatically. To run it by hand: pick the workflow → **Run workflow**.
3. When the run is green, open it and scroll to **Artifacts**. Download **TouchFlowAutomation-debug-apk** (a zip) and unzip it → `app-debug.apk`.
4. If the run is red, open the failing step and send me the log; a first build of unseen code may need small fixes.

The workflow: checkout → JDK 17 → Android SDK → Gradle 8.5 → `gradle :app:assembleDebug` → upload `app/build/outputs/apk/debug/*.apk`.
(No Gradle wrapper jar is committed; CI installs Gradle itself. Opening the project in Android Studio generates a wrapper.)

## Install
Copy `app-debug.apk` to the phone, open it, allow "install unknown apps" for your file manager, install.

## Magisk / root permission
1. Open TouchFlow → **Request / re-check root**. Read the explanation → **Continue**.
2. Magisk shows a prompt → **Grant**.
3. If you pressed Deny: Magisk → **Superuser** tab → TouchFlow Automation → enable. (Or delete its entry so the prompt returns.)
4. The Root card shows **GRANTED** and the `uid=0` line. TouchFlow never runs a privileged command silently: every one is
   listed in **Settings → Root command log**. Only these are ever used: `id`, `getevent -p`, `cat /dev/input/eventN` (read),
   `cat > /dev/input/eventN` (write), and `kill <pid of its own helper>`.

## Overlay permission
Main screen → **Grant overlay permission** → Open settings → TouchFlow Automation → enable *Allow display over other apps*.
On Android 13 also allow notifications when asked (needed to see the running-service notification with its STOP button).

## First-time setup of the touchscreen
**Settings → Touchscreen device**
- *Scan input devices & choose* lists every `/dev/input/eventX` (✔ = looks like a touch surface, ★ = best guess).
- *Detect by touching the screen*: touch the screen for 10 s; the device that reacts is selected. Most reliable.
- *Test whether replay works*: writes one harmless `SYN_REPORT` to the device and tells you if the kernel/SELinux accepted it.

## Using it
1. Main → **Start Recording** (the app minimises; the floating panel stays on top).
2. Use any app normally. Every touch, move, long-press and multi-touch gesture is captured with timing.
3. Tap **STOP** on the panel. The recording is validated and saved (*Recordings* screen).
4. Open the target app at the same starting state, tap **REPLAY** on the panel (a start delay, default 3 s, lets you switch apps).
   **STOP** cancels immediately and lifts any finger that is down. **PAUSE** pauses recording (time and touches while paused are
   discarded) or pauses replay at the next gap between gestures. **CLOSE** stops the session and removes the panel.
5. Drag the panel by its status line. Touches on the panel itself are removed from recordings automatically.

Recordings screen: name, date/time, duration, event count, **Replay / Rename / Delete**; tap an item to see its decoded events.
Settings: replay speed, repeat count (max 50, never infinite), pause between repeats, start delay, max recording length.

## How it works
| Part | File |
|---|---|
| Fixed, whitelisted root commands, command log | `root/RootShell.kt` |
| `getevent -p` parser, touchscreen scoring, detect-by-touch | `input/InputDeviceScanner.kt`, `input/InputModels.kt` |
| Binary `input_event` stream parser (auto 24/16-byte ABI) | `input/EventStreamParser.kt` |
| Multi-touch state (finger down?) | `input/ContactTracker.kt` |
| Recorder (drops panel/paused gestures, trims unfinished gesture) | `record/RecorderEngine.kt` |
| Replay engine (ns-scheduled frames, pause, immediate stop, finger release) | `replay/ReplayEngine.kt` |
| Validation + device compatibility check | `replay/RecordingValidator.kt` |
| Storage: `files/recordings/<id>/meta.json` + `events.csv` | `storage/` |
| Foreground service + draggable overlay | `service/OverlayService.kt` |
| Single state machine (one recorder/replayer at a time) | `service/SessionController.kt` |

Events are read with `cat` (unbuffered, kernel timestamps → exact timing) and replayed by streaming `struct input_event` into
`cat > /dev/input/eventX`, the same kernel interface `sendevent` uses, but without starting a process per event (which would destroy timing).

## Safety
Local storage only, no INTERNET permission. Only touch event types are allowed (no power/volume keys). Replay is refused for invalid recordings
(no touch-up, starts mid-touch, wrong device name, different panel resolution, too many fingers). Repeats are capped, no infinite loops.
Crash handler lifts injected fingers and stops root helpers. Notification has STOP.

## Known limitations (be aware)
- Injection can be blocked by kernel or SELinux policy on some devices → the app says so; no fallback exists without a different mechanism (e.g. `uinput`, `adb`/Accessibility), which are not implemented.
- Replay uses raw panel coordinates: the app/screen must be in the same state and orientation as when recorded (a warning is shown if rotation differs).
- Stopping via the notification (instead of the panel) can record the notification-shade swipe, because it is a real touch outside the panel.
- Apps/games that detect injected input (Play Integrity-style checks) may react.
- Timing precision is a few ms (user-space scheduling + pipe), not hard real-time.

## Testing status (honest)
Done in a sandbox without Android SDK / Kotlin compiler / network:
- Project structure, manifest components vs classes, package-directory match, resource references, XML well-formedness, workflow YAML: checked.
- Brace balance and internal imports: checked by script. **No Kotlin compilation was possible.**
- Core algorithms (getevent parsing, 16/24-byte event detection, gesture tracking, validation, panel-gesture dropping, pause time removal) were re-implemented in Python and tested: `tools/logic_sanity_test.py`. This checks the logic, not the Kotlin code.
- **No touchscreen, root or replay testing was possible.** Nothing is verified on hardware.

Run `python3 tools/logic_sanity_test.py` to repeat the logic checks.

## Troubleshooting
- *"Cannot read /dev/input/eventX"*: wrong device or SELinux denial → rescan / *Detect by touching*.
- *Recording has no events*: touchscreen not the selected device.
- *Replay NOT SUPPORTED*: your kernel/SELinux blocks injection on that node; see message in Settings test.
- *Root DENIED*: see Magisk section. Verify `su -c id` works in a terminal app.
