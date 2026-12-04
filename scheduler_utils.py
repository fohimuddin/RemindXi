"""
System: RemindXi - Automated Jio VoIP Voice Reminder System
Author: Fohimuddin Ahmed
Module: scheduler_utils.py (Config Loader, CSV Logger, Clash Resolver, Network Check & Task Helper)
"""

import csv
import json
import os
import re
import socket
import subprocess
from datetime import datetime, timedelta
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
RECORDINGS_DIR = os.path.join(BASE_DIR, "recordings")
TRIGGER_SCRIPT = os.path.join(BASE_DIR, "trigger_call.py")
CSV_LOG_PATH = os.path.join(BASE_DIR, "remindxi_log.csv")
ACTIVE_CALL_META = os.path.join(BASE_DIR, "active_call.json")
CONTACTS_PATH = os.path.join(BASE_DIR, "quick_contacts.json")


def load_config():
    if not os.path.exists(CONFIG_PATH):
        raise FileNotFoundError(
            f"Missing {CONFIG_PATH}. Copy config.example.json to config.json and fill in your values."
        )
    with open(CONFIG_PATH, mode="r", encoding="utf-8") as f:
        return json.load(f)


CFG = load_config()
BOT_TOKEN = CFG["bot_token"]
ALLOWED_USER_ID = int(CFG["allowed_user_id"])
SIP_DOMAIN = CFG.get("sip_domain", "ims.jio.com")
JIO_ROUTER_IP = CFG.get("jio_router_ip", "192.168.29.1")
RUSTONE_EXE = CFG["rustone_exe"]
PYTHON_EXE = CFG["python_exe"]
CABLE_INPUT_DEVICE_ID = int(CFG["cable_input_device_id"])

CLASH_BUFFER_MINUTES = 3
MAX_RETRIES = 2
MAX_QUICK_CONTACTS = 5
MAX_AUDIO_SECONDS = 30

DT_DISPLAY_FMT = "%d/%m/%Y %I:%M %p"      # Example: 03/12/2026 09:30 AM
TS_DISPLAY_FMT = "%d/%m/%Y %I:%M:%S %p"   # Example: 03/12/2026 09:30:15 AM
DATE_ONLY_FMT = "%d/%m/%Y"                # Example: 03/12/2026
TIME_ONLY_FMT = "%I:%M %p"                # Example: 09:30 AM

CSV_HEADERS = [
    "task_id",
    "scheduled_datetime",
    "phone_number",
    "wav_file",
    "attempt",
    "created_at",
    "status",
]


def format_dt(dt_obj):
    return dt_obj.strftime(DT_DISPLAY_FMT)


def format_ts(dt_obj):
    return dt_obj.strftime(TS_DISPLAY_FMT)


def parse_user_date(raw_text):
    cleaned = raw_text.strip()
    if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", cleaned):
        raise ValueError("Date format mismatch")
    return datetime.strptime(cleaned, DATE_ONLY_FMT).date()


def parse_user_time(raw_text):
    cleaned = re.sub(r"\s+", " ", raw_text.strip()).upper()
    if not re.fullmatch(r"(0[1-9]|1[0-2]):[0-5]\d (AM|PM)", cleaned):
        raise ValueError("Time format mismatch")
    return datetime.strptime(cleaned, TIME_ONLY_FMT).time()


def parse_user_datetime(raw_text):
    cleaned = re.sub(r"\s+", " ", raw_text.strip()).upper()
    if not re.fullmatch(r"\d{2}/\d{2}/\d{4} (0[1-9]|1[0-2]):[0-5]\d (AM|PM)", cleaned):
        raise ValueError("Format mismatch")
    return datetime.strptime(cleaned, DT_DISPLAY_FMT)


def is_valid_10_digit_number(raw_text):
    return bool(re.fullmatch(r"\d{10}", raw_text))


def check_network_and_jio_ready():
    try:
        with socket.create_connection(("8.8.8.8", 53), timeout=3):
            pass
    except OSError:
        return False, "Internet connection is down."

    jio_reachable = False
    for port in (80, 443, 53):
        try:
            with socket.create_connection((JIO_ROUTER_IP, port), timeout=2):
                jio_reachable = True
                break
        except OSError:
            continue

    if not jio_reachable:
        return False, f"Jio Router ({JIO_ROUTER_IP}) is unreachable."

    return True, "OK"


def ensure_storage_exists():
    os.makedirs(RECORDINGS_DIR, exist_ok=True)
    if not os.path.exists(CSV_LOG_PATH):
        with open(CSV_LOG_PATH, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_HEADERS)
    if not os.path.exists(CONTACTS_PATH):
        with open(CONTACTS_PATH, mode="w", encoding="utf-8") as f:
            json.dump([], f, indent=2)


def load_quick_contacts():
    ensure_storage_exists()
    try:
        with open(CONTACTS_PATH, mode="r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_quick_contacts(contacts_list):
    ensure_storage_exists()
    with open(CONTACTS_PATH, mode="w", encoding="utf-8") as f:
        json.dump(contacts_list[:MAX_QUICK_CONTACTS], f, indent=2)


def get_contact_label(phone_number):
    for c in load_quick_contacts():
        if c.get("number") == phone_number:
            return f"{c['name']} ({phone_number})"
    return phone_number


def get_upcoming_reminders():
    ensure_storage_exists()
    upcoming = []
    with open(CSV_LOG_PATH, mode="r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("status") in ("SCHEDULED", "RETRY_SCHEDULED"):
                try:
                    dt = datetime.strptime(row["scheduled_datetime"], DT_DISPLAY_FMT)
                    row["_dt"] = dt
                    upcoming.append(row)
                except (ValueError, KeyError):
                    continue
    upcoming.sort(key=lambda r: r["_dt"])
    return upcoming


def load_active_scheduled_times():
    return [row["_dt"] for row in get_upcoming_reminders()]


def resolve_schedule_clash(requested_dt):
    existing_dts = load_active_scheduled_times()
    adjusted_dt = requested_dt
    clashed = False

    while True:
        conflict_dt = None
        for dt in existing_dts:
            if abs((adjusted_dt - dt).total_seconds()) < CLASH_BUFFER_MINUTES * 60:
                conflict_dt = dt
                break

        if conflict_dt is not None:
            clashed = True
            adjusted_dt = conflict_dt + timedelta(minutes=CLASH_BUFFER_MINUTES)
        else:
            break

    return adjusted_dt, clashed


def append_reminder_to_csv(task_id, run_dt, phone_number, wav_path, attempt=1, status="SCHEDULED"):
    ensure_storage_exists()
    with open(CSV_LOG_PATH, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            task_id,
            format_dt(run_dt),
            phone_number,
            wav_path,
            attempt,
            format_ts(datetime.now()),
            status,
        ])


def update_task_status_in_csv(task_id, new_status):
    ensure_storage_exists()
    rows = []
    target_row = None
    with open(CSV_LOG_PATH, mode="r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("task_id") == task_id:
                row["status"] = new_status
                target_row = dict(row)
            rows.append(row)

    with open(CSV_LOG_PATH, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        writer.writeheader()
        writer.writerows(rows)

    return target_row


def register_windows_task(task_id, run_dt, target_number, wav_path, attempt):
    date_arg = run_dt.strftime("%d/%m/%Y")
    time_arg = run_dt.strftime("%H:%M")
    task_cmd = f'"{PYTHON_EXE}" "{TRIGGER_SCRIPT}" "{task_id}" "{target_number}" "{wav_path}" "{attempt}"'

    schtasks_cmd = [
        "schtasks", "/Create",
        "/TN", task_id,
        "/TR", task_cmd,
        "/SC", "ONCE",
        "/SD", date_arg,
        "/ST", time_arg,
        "/F"
    ]
    return subprocess.run(
        schtasks_cmd,
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def delete_windows_task(task_id):
    return subprocess.run(
        ["schtasks", "/Delete", "/TN", task_id, "/F"],
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def send_telegram_alert(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    err_log = os.path.join(BASE_DIR, "telegram_error.log")
    for verify_ssl in (True, False):
        for mode in ("Markdown", None):
            payload = {"chat_id": ALLOWED_USER_ID, "text": text}
            if mode:
                payload["parse_mode"] = mode
            try:
                resp = requests.post(url, data=payload, timeout=10, verify=verify_ssl)
                if resp.ok:
                    return True
            except Exception as e:
                with open(err_log, "a", encoding="utf-8") as ef:
                    ef.write(f"[{format_ts(datetime.now())}] verify={verify_ssl} mode={mode} error={e}\n")
    return False
