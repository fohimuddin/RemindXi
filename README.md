# RemindXi

**Automated Jio VoIP voice reminders, scheduled from Telegram.**

You send a voice note to a Telegram bot and pick a contact, date and time. At that minute, Windows Task Scheduler places an outbound Jio VoIP call through [JFC-RusTone](https://github.com/JFC-Group/JFC-RusTone), plays your recording twice into the call via VB-CABLE, hangs up, and sends a delivery receipt back to Telegram.

**Platform:** Windows 10/11 · JioFiber / JioAirFiber · Telegram
**Author:** Fohimuddin Ahmed

## Features

- Guided Telegram flow: contact → date → time → voice note (max 30 s)
- 5 quick-select contacts, inline date/time pickers, typed fallbacks
- Voice note converted to 16 kHz mono WAV (FFmpeg) and played twice into the call
- Automatic hangup and Telegram receipt (answered time, ended time, attempt)
- Up to 2 automatic retries (+3 min) when a call goes unanswered
- Schedule-clash resolver (reminders kept at least 3 min apart)
- Outage watchdog: missed calls are rescheduled once internet and the Jio router are back
- CSV audit log of every scheduled, completed, retried, cancelled or recovered call
- Only your Telegram user ID is authorised

## How it works

```
Telegram (phone) ──► bot_listener.py ──► Windows Task Scheduler (one-off task)
                                              │ at scheduled minute
                                              ▼
                                       trigger_call.py ── network check ──► RusTone dials sip:0<number>@ims.jio.com
                                                                                │ call answered
                                                                                ▼
                                                                       play_and_hangup.py ──► VB-CABLE ──► call audio (x2)
                                                                                │ call ends
                                                                                ▼
                                                                       handle_call_end.py ──► Telegram receipt / retry
```

## Repository layout

| Path | Purpose |
| --- | --- |
| `bot_listener.py` | Telegram bot, menus, pickers, outage watchdog |
| `scheduler_utils.py` | Config loader, CSV log, clash resolver, network check, Task Scheduler helpers |
| `trigger_call.py` | Pre-call network check and SIP dialer (adds Jio `0` prefix) |
| `play_and_hangup.py` | RusTone *On Call Connected* hook: plays WAV to VB-CABLE, hangs up |
| `handle_call_end.py` | RusTone *On Call Disconnected* hook: receipt and retry engine |
| `config.example.json` | Template for your private `config.json` |
| `scripts/` | PowerShell helpers: detect config values, install/remove silent startup |
| `docs/SETUP_GUIDE.md` | Full step-by-step setup, operations reference and troubleshooting |

Runtime files (`config.json`, `quick_contacts.json`, `remindxi_log.csv`, `active_call.json`, `recordings/*`) are created locally and are git-ignored.

## Quick start

```powershell
git clone https://github.com/<your-username>/RemindXi.git C:\RemindXi
cd C:\RemindXi
pip install -r requirements.txt
.\scripts\detect_config.ps1          # prints python_exe, rustone_exe, cable_input_device_id
copy config.example.json config.json # then edit it with your values
.\scripts\install_startup.ps1        # silent startup + launch
```

Before that you need Python 3.11+, FFmpeg, VB-CABLE, JFC-RusTone (registered with your Jio number) and a Telegram bot token. See **[docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)** for every step, including the RusTone hook configuration.

## Security notes

- `config.json` holds your bot token. It is git-ignored: never commit it. If a token leaks, revoke it with `/revoke` in @BotFather.
- The bot ignores every Telegram user except `allowed_user_id`.

## Acknowledgments

Built upon [JFC-RusTone](https://github.com/JFC-Group/JFC-RusTone) by [JFC-Group](https://github.com/JFC-Group) and [RusTone](https://github.com/itsyourap) by [itsyourap](https://github.com/itsyourap).

## License

MIT, see [LICENSE](LICENSE). JFC-RusTone and VB-CABLE are separate products with their own licences and are not bundled here.
