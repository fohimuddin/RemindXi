# RemindXi Setup Guide

Complete walkthrough for installing, configuring and operating RemindXi on Windows 10/11 with JioFiber or JioAirFiber.

## Contents

1. [Requirements](#1-requirements)
2. [Install prerequisites](#2-install-prerequisites)
3. [Create the Telegram bot](#3-create-the-telegram-bot)
4. [Get the code and install dependencies](#4-get-the-code-and-install-dependencies)
5. [Detect your config values](#5-detect-your-config-values)
6. [Create config.json](#6-create-configjson)
7. [Configure JFC-RusTone](#7-configure-jfc-rustone)
8. [Start RemindXi (silent background startup)](#8-start-remindxi)
9. [Daily operations](#9-daily-operations)
10. [Audit log and statuses](#10-audit-log-and-statuses)
11. [Configuration reference](#11-configuration-reference)
12. [Troubleshooting](#12-troubleshooting)
13. [Updating and uninstalling](#13-updating-and-uninstalling)

---

## 1. Requirements

| Item | Notes |
| --- | --- |
| Windows 10 / 11 | Must stay powered on and logged in, since Task Scheduler jobs run on this PC |
| JioFiber or JioAirFiber | The PC must be on the Jio Wi-Fi/LAN (router default `192.168.29.1`) |
| Jio-registered mobile number | Receives the OTP when registering RusTone |
| Python 3.11+ | Added to `PATH` |
| FFmpeg | `ffmpeg.exe` on `PATH` |
| VB-CABLE | Virtual audio driver |
| JFC-RusTone | SIP client used to place the call |
| Telegram account | To create the bot and send reminders |

## 2. Install prerequisites

1. **Python 3.11+** from [python.org/downloads](https://www.python.org/downloads/). Tick **Add python.exe to PATH**.
2. **FFmpeg** from [ffmpeg.org](https://ffmpeg.org/download.html#build-windows), or `winget install Gyan.FFmpeg`. Check with `ffmpeg -version`.
3. **VB-CABLE** from [vb-audio.com/Cable](https://vb-audio.com/Cable/). Extract the ZIP, right-click `VBCABLE_Setup_x64.exe` → **Run as administrator** → **Install Driver**. Reboot if prompted.
4. **JFC-RusTone**: download `rustone__x64-setup.exe` from the [Releases page](https://github.com/JFC-Group/JFC-RusTone/releases) and install it.

## 3. Create the Telegram bot

1. In Telegram open **@BotFather**, send `/newbot`, name it `RemindXi`, and copy the **HTTP API token**.
2. Open **@userinfobot**, tap **Start**, and copy your numeric **User ID**.
3. Optional: set `assets/remindxi_logo.jpg` as the bot avatar through BotFather (`/setuserpic`).

## 4. Get the code and install dependencies

```powershell
git clone https://github.com/<your-username>/RemindXi.git C:\RemindXi
cd C:\RemindXi
pip install -r requirements.txt
```

You can use another drive (for example `D:\RemindXi`). The code locates itself relative to its own folder; just use the same path in the RusTone hooks (step 7).

## 5. Detect your config values

```powershell
.\scripts\detect_config.ps1
```

It prints:

```
python_exe            : C:\Python314\python.exe
rustone_exe           : C:\Users\You\AppData\Local\RusTone\rustone.exe
cable_input_device_id : 6
```

Keep these three values for the next step. `cable_input_device_id` is the **MME** device index of `CABLE Input (VB-Audio Virtual Cable)`.

## 6. Create config.json

```powershell
copy config.example.json config.json
notepad config.json
```

```json
{
  "bot_token": "YOUR_TELEGRAM_BOT_TOKEN",
  "allowed_user_id": 123456789,
  "sip_domain": "ims.jio.com",
  "jio_router_ip": "192.168.29.1",
  "base_dir": "C:\\RemindXi",
  "rustone_exe": "C:\\Users\\You\\AppData\\Local\\RusTone\\rustone.exe",
  "python_exe": "C:\\Python314\\python.exe",
  "cable_input_device_id": 6
}
```

Use double backslashes in JSON paths. This file is git-ignored; never commit it.

## 7. Configure JFC-RusTone

1. Open RusTone while connected to your JioFiber / JioAirFiber network.
2. **Settings (gear) → General → Accounts → Connect JioFiber/AirFiber** → **Register this device permanently** → enter the SMS OTP. The account indicator should turn **green** (SIP domain `ims.jio.com`).
3. **Settings → Audio**: set **Microphone** to `CABLE Output (VB-Audio Virtual Cable)`.
4. **Settings → Commands / Hooks** (use your own `python_exe` and install folder):
   - **On Call Connected:** `"C:\Python314\python.exe" C:\RemindXi\play_and_hangup.py`
   - **On Call Disconnected:** `"C:\Python314\python.exe" C:\RemindXi\handle_call_end.py`
5. **Settings → Calls / General**: set **Auto Hangup / Ring Timeout** to `35`–`40` seconds and enable **Minimize to tray / Start minimized**.

## 8. Start RemindXi

Run once from PowerShell:

```powershell
.\scripts\install_startup.ps1
```

This writes `RemindXi_SilentStart.vbs` into your Windows Startup folder (RusTone minimized, `bot_listener.py` hidden) and launches it now. The output should list both `rustone.exe` and a `python.exe ... bot_listener.py` process.

For debugging, run the bot in a visible console instead:

```powershell
python bot_listener.py
```

Then open your bot in Telegram and send `/start`.

## 9. Daily operations

| Button / command | Action |
| --- | --- |
| **New Reminder** (`/reminder`) | Pick a quick contact or type a 10-digit number → pick a date (or type `DD/MM/YYYY`) → pick a time (or type `HH:MM AM/PM`) → send a voice note (max 30 s) |
| **Upcoming Reminders** (`/upcoming`) | Lists scheduled and retry calls in time order with Task IDs |
| **Cancel Reminder** (`/cancelreminder`) | Tap a reminder to delete its scheduled task, remove unused audio and mark it `CANCELED` |
| **Quick Contacts** (`/contacts`) | Manage 5 saved name + 10-digit number slots |
| `/cancel` | Abort the current input flow |

Rules worth knowing:

- Numbers are exactly 10 digits, with no `+91` and no spaces. The dialer adds the Jio `0` prefix itself.
- Two reminders closer than 3 minutes are auto-shifted to +3 minutes.
- Unanswered calls are retried up to 2 times, 3 minutes apart.
- If the internet or router is down at call time, the call is marked `MISSED_OFFLINE` and rescheduled automatically once connectivity returns.

## 10. Audit log and statuses

`remindxi_log.csv` is created automatically:

```csv
task_id,scheduled_datetime,phone_number,wav_file,attempt,created_at,status
RemindXi_a1b2c3d4,03/12/2026 08:30 PM,9876543210,C:\RemindXi\recordings\a1b2c3d4.wav,1,03/12/2026 07:38:10 PM,COMPLETED
```

| Status | Meaning |
| --- | --- |
| `SCHEDULED` | Waiting for its time |
| `RETRY_SCHEDULED` | A retry is queued |
| `COMPLETED` | Call answered and message played |
| `UNANSWERED_ATTEMPT_n` | Attempt *n* was not answered; a retry was queued |
| `UNANSWERED_FINAL` | All 3 attempts unanswered |
| `MISSED_OFFLINE` | Network or Jio router was down at call time |
| `RECOVERED_RESCHEDULED` | Missed call re-queued after recovery |
| `CANCELED` | Cancelled from Telegram |

## 11. Configuration reference

**`config.json`**

| Key | Meaning |
| --- | --- |
| `bot_token` | Telegram bot API token |
| `allowed_user_id` | The only Telegram user ID the bot responds to |
| `sip_domain` | Jio SIP domain (`ims.jio.com`) |
| `jio_router_ip` | Router IP used for the pre-call reachability check |
| `base_dir` | Install folder (informational; code resolves its own folder) |
| `rustone_exe` | Full path to `rustone.exe` |
| `python_exe` | Full path to the Python used by scheduled tasks |
| `cable_input_device_id` | MME index of `CABLE Input` |

**Constants in `scheduler_utils.py`**

| Constant | Default | Meaning |
| --- | --- | --- |
| `CLASH_BUFFER_MINUTES` | 3 | Minimum gap between reminders and retry delay |
| `MAX_RETRIES` | 2 | Retries after the first unanswered attempt |
| `MAX_QUICK_CONTACTS` | 5 | Quick-contact slots |
| `MAX_AUDIO_SECONDS` | 30 | Longest accepted voice note |

## 12. Troubleshooting

| Symptom | Check |
| --- | --- |
| `Missing ...config.json` on start | Copy `config.example.json` to `config.json` and fill it in |
| Bot does not respond | Is `bot_listener.py` running (Task Manager / step 8 output)? Is `allowed_user_id` your own ID? |
| Task creation fails (`Failed to schedule Windows task`) | The message shows the `schtasks` error. `schtasks /SD` expects the date in your Windows regional format; the code sends `DD/MM/YYYY`, so set the region's short date to day/month/year, or adapt `register_windows_task` |
| Call never starts | Is RusTone's account indicator green? Is the PC on the Jio network and reachable at `jio_router_ip`? |
| Call connects but the recipient hears nothing | RusTone microphone must be `CABLE Output`; `cable_input_device_id` must be the **MME** `CABLE Input` index; re-run `detect_config.ps1` |
| Hooks do nothing | Hook commands must use the exact `python_exe` and folder path; check quotes |
| Voice note rejected | Longer than 30 s, or `ffmpeg` is not on `PATH` |
| Calls marked `MISSED_OFFLINE` repeatedly | Router IP differs from `192.168.29.1`; update `jio_router_ip` |
| Reminder did not fire | The PC was off or asleep at the scheduled time; the watchdog reschedules it once the bot is running again |

## 13. Updating and uninstalling

**Update**

```powershell
cd C:\RemindXi
git pull
pip install -r requirements.txt
.\scripts\uninstall_startup.ps1
.\scripts\install_startup.ps1
```

**Uninstall:** run `.\scripts\uninstall_startup.ps1`, delete any remaining `RemindXi_*` tasks in Task Scheduler, and remove the folder.
