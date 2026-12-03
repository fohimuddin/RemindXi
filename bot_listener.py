"""
System: RemindXi - Automated Jio VoIP Voice Reminder System
Author: Fohimuddin Ahmed
Module: bot_listener.py (Telegram Bot, Shortcut Menu, 30s Audio Limit, Pickers & Outage Watchdog)
"""

import csv
import os
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta
import telebot
from telebot.types import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from scheduler_utils import (
    ALLOWED_USER_ID,
    BOT_TOKEN,
    CSV_HEADERS,
    CSV_LOG_PATH,
    DATE_ONLY_FMT,
    DT_DISPLAY_FMT,
    MAX_AUDIO_SECONDS,
    MAX_QUICK_CONTACTS,
    RECORDINGS_DIR,
    append_reminder_to_csv,
    check_network_and_jio_ready,
    delete_windows_task,
    ensure_storage_exists,
    format_dt,
    get_contact_label,
    get_upcoming_reminders,
    is_valid_10_digit_number,
    load_quick_contacts,
    parse_user_date,
    parse_user_datetime,
    parse_user_time,
    register_windows_task,
    resolve_schedule_clash,
    save_quick_contacts,
    send_telegram_alert,
    update_task_status_in_csv,
)

bot = telebot.TeleBot(BOT_TOKEN)
user_sessions = {}

BTN_NEW_REMINDER = "New Reminder"
BTN_UPCOMING = "Upcoming Reminders"
BTN_CANCEL_REMINDER = "Cancel Reminder"
BTN_CONTACTS = "Quick Contacts"


def is_authorized(message_or_call):
    return message_or_call.from_user.id == ALLOWED_USER_ID


def register_bot_shortcut_menu():
    try:
        bot.set_my_commands([
            BotCommand("reminder", "Schedule a new RemindXi voice call"),
            BotCommand("upcoming", "View all upcoming scheduled reminders"),
            BotCommand("cancelreminder", "Cancel an upcoming scheduled reminder"),
            BotCommand("contacts", "Manage your 5 quick-select contacts"),
            BotCommand("cancel", "Abort current setup"),
        ])
    except Exception:
        pass


def get_main_shortcut_keyboard():
    kb = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        KeyboardButton(BTN_NEW_REMINDER),
        KeyboardButton(BTN_UPCOMING),
        KeyboardButton(BTN_CANCEL_REMINDER),
        KeyboardButton(BTN_CONTACTS),
    )
    return kb


def recover_missed_calls_worker():
    while True:
        time.sleep(30)
        try:
            ready, _ = check_network_and_jio_ready()
            if not ready:
                continue

            ensure_storage_exists()
            now = datetime.now()
            rows = []
            missed_entries = []

            with open(CSV_LOG_PATH, mode="r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    status = row.get("status", "")
                    if status == "MISSED_OFFLINE":
                        row["status"] = "RECOVERED_RESCHEDULED"
                        missed_entries.append(dict(row))
                    elif status in ("SCHEDULED", "RETRY_SCHEDULED"):
                        try:
                            sched_dt = datetime.strptime(row["scheduled_datetime"], DT_DISPLAY_FMT)
                            if sched_dt < (now - timedelta(minutes=2)):
                                row["status"] = "RECOVERED_RESCHEDULED"
                                missed_entries.append(dict(row))
                        except ValueError:
                            pass
                    rows.append(row)

            if not missed_entries:
                continue

            with open(CSV_LOG_PATH, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
                writer.writeheader()
                writer.writerows(rows)

            for entry in missed_entries:
                orig_task_id = entry["task_id"]
                number = entry["phone_number"]
                wav_path = entry["wav_file"]
                attempt = int(entry.get("attempt", 1))

                if not os.path.exists(wav_path):
                    continue

                base_recovery_dt = (datetime.now() + timedelta(minutes=1)).replace(second=0, microsecond=0)
                final_dt, _ = resolve_schedule_clash(base_recovery_dt)

                clean_base = orig_task_id.split("_rec")[0]
                rec_task_id = f"{clean_base}_rec_{uuid.uuid4().hex[:4]}"

                res = register_windows_task(rec_task_id, final_dt, number, wav_path, attempt=attempt)
                if res.returncode == 0:
                    append_reminder_to_csv(
                        rec_task_id,
                        final_dt,
                        number,
                        wav_path,
                        attempt=attempt,
                        status="SCHEDULED",
                    )
                    send_telegram_alert(
                        f"*RemindXi Outage Recovery*\n"
                        f"Internet & Jio VoIP are back online. Rescheduled missed call:\n"
                        f"- **Number:** `{number}`\n"
                        f"- **New Time:** `{format_dt(final_dt)}`\n"
                        f"- **Original Task:** `{orig_task_id}`"
                    )
        except Exception:
            pass


def build_date_picker_markup():
    today = datetime.now().date()
    markup = InlineKeyboardMarkup(row_width=2)
    buttons = []
    for offset in range(7):
        d = today + timedelta(days=offset)
        if offset == 0:
            label = f"Today ({d.strftime('%d/%m')})"
        elif offset == 1:
            label = f"Tomorrow ({d.strftime('%d/%m')})"
        else:
            label = f"{d.strftime('%a, %d/%m/%Y')}"
        buttons.append(InlineKeyboardButton(label, callback_data=f"pick_date_{d.strftime(DATE_ONLY_FMT)}"))

    markup.add(*buttons)
    markup.add(InlineKeyboardButton("Type Custom Date (DD/MM/YYYY)", callback_data="pick_custom_date"))
    return markup


def build_time_picker_markup(selected_date):
    now = datetime.now()
    markup = InlineKeyboardMarkup(row_width=3)
    buttons = []

    if selected_date == now.date():
        for mins in (2, 5, 15, 30):
            target_dt = (now + timedelta(minutes=mins)).replace(second=0, microsecond=0)
            if target_dt.date() == selected_date:
                t_str = target_dt.strftime("%I:%M %p")
                buttons.append(InlineKeyboardButton(f"+{mins}m ({t_str})", callback_data=f"pick_time_{t_str}"))

    preset_times = [
        "08:00 AM", "09:00 AM", "10:00 AM",
        "11:30 AM", "01:00 PM", "03:00 PM",
        "05:00 PM", "07:00 PM", "09:00 PM",
    ]
    for t_str in preset_times:
        t_obj = parse_user_time(t_str)
        candidate_dt = datetime.combine(selected_date, t_obj)
        if candidate_dt > now:
            buttons.append(InlineKeyboardButton(t_str, callback_data=f"pick_time_{t_str}"))

    if buttons:
        markup.add(*buttons)
    markup.add(InlineKeyboardButton("Type Custom Time (HH:MM AM/PM)", callback_data="pick_custom_time"))
    return markup


@bot.message_handler(commands=["start", "help"])
def handle_help(message):
    if not is_authorized(message):
        return
    user_sessions.pop(message.from_user.id, None)
    bot.reply_to(
        message,
        "*RemindXi* - Automated Jio VoIP Voice Reminder System\n"
        "_Created by Fohimuddin Ahmed_\n\n"
        "Use the shortcut buttons below or tap `/` for commands:\n"
        "- `/reminder` - Schedule a new voice reminder (max 30s)\n"
        "- `/upcoming` - View upcoming scheduled reminders\n"
        "- `/cancelreminder` - Cancel a scheduled reminder\n"
        "- `/contacts` - Manage your 5 quick-select contacts\n"
        "- `/cancel` - Abort current input flow",
        reply_markup=get_main_shortcut_keyboard(),
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["cancel"])
def handle_cancel(message):
    if not is_authorized(message):
        return
    user_sessions.pop(message.from_user.id, None)
    bot.reply_to(
        message,
        "RemindXi current input canceled.",
        reply_markup=get_main_shortcut_keyboard(),
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["upcoming"])
@bot.message_handler(func=lambda m: m.text == BTN_UPCOMING)
def handle_upcoming_reminders(message):
    if not is_authorized(message):
        return
    upcoming = get_upcoming_reminders()
    if not upcoming:
        bot.reply_to(
            message,
            "*RemindXi - Upcoming Reminders*\nNo upcoming reminders scheduled right now.",
            reply_markup=get_main_shortcut_keyboard(),
            parse_mode="Markdown",
        )
        return

    lines = ["*RemindXi - Upcoming Reminders*\n"]
    for idx, row in enumerate(upcoming, start=1):
        contact_display = get_contact_label(row["phone_number"])
        status_tag = "Retry" if row["status"] == "RETRY_SCHEDULED" else "Scheduled"
        lines.append(
            f"{idx}. `{row['scheduled_datetime']}`\n"
            f"   * **To:** `{contact_display}`\n"
            f"   * **Task ID:** `{row['task_id']}` ({status_tag}, Attempt {row['attempt']})"
        )

    bot.reply_to(
        message,
        "\n".join(lines),
        reply_markup=get_main_shortcut_keyboard(),
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["cancelreminder"])
@bot.message_handler(func=lambda m: m.text == BTN_CANCEL_REMINDER)
def handle_cancel_reminder_menu(message):
    if not is_authorized(message):
        return
    upcoming = get_upcoming_reminders()
    if not upcoming:
        bot.reply_to(
            message,
            "*RemindXi - Cancel Reminder*\nThere are no upcoming reminders to cancel.",
            reply_markup=get_main_shortcut_keyboard(),
            parse_mode="Markdown",
        )
        return

    markup = InlineKeyboardMarkup(row_width=1)
    for row in upcoming:
        label = f"Cancel: {row['scheduled_datetime']} - {get_contact_label(row['phone_number'])}"
        markup.add(InlineKeyboardButton(label, callback_data=f"del_task_{row['task_id']}"))

    bot.reply_to(
        message,
        "*RemindXi - Cancel Scheduled Reminder*\nTap a reminder below to cancel and delete it:",
        reply_markup=markup,
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("del_task_"))
def handle_delete_task_callback(call):
    if not is_authorized(call):
        return
    task_id = call.data[len("del_task_"):]
    delete_windows_task(task_id)
    canceled_row = update_task_status_in_csv(task_id, "CANCELED")

    if canceled_row and canceled_row.get("wav_file"):
        wav_path = canceled_row["wav_file"]
        still_used = any(r.get("wav_file") == wav_path for r in get_upcoming_reminders())
        if not still_used and os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except OSError:
                pass

    bot.answer_callback_query(call.id, "Reminder canceled.")
    if canceled_row:
        bot.edit_message_text(
            f"*RemindXi - Reminder Canceled*\n"
            f"- **Task ID:** `{task_id}`\n"
            f"- **Number:** `{canceled_row['phone_number']}`\n"
            f"- **Was Scheduled:** `{canceled_row['scheduled_datetime']}`",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="Markdown",
        )
    else:
        bot.edit_message_text(
            f"Task `{task_id}` has been marked `CANCELED`.",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="Markdown",
        )


def build_contacts_management_markup():
    contacts = load_quick_contacts()
    markup = InlineKeyboardMarkup(row_width=1)
    for idx in range(MAX_QUICK_CONTACTS):
        if idx < len(contacts):
            c = contacts[idx]
            btn_text = f"Slot {idx + 1}: {c['name']} ({c['number']}) - Tap to Update"
        else:
            btn_text = f"Slot {idx + 1}: [Empty] - Tap to Add"
        markup.add(InlineKeyboardButton(btn_text, callback_data=f"edit_slot_{idx}"))
    return markup


@bot.message_handler(commands=["contacts"])
@bot.message_handler(func=lambda m: m.text == BTN_CONTACTS)
def handle_contacts_menu(message):
    if not is_authorized(message):
        return
    user_sessions.pop(message.from_user.id, None)
    bot.reply_to(
        message,
        "*RemindXi - Quick-Select Contacts (Max 5)*\n"
        "Select a slot below to add or update a frequently used 10-digit number:",
        reply_markup=build_contacts_management_markup(),
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("edit_slot_"))
def handle_edit_slot_callback(call):
    if not is_authorized(call):
        return
    slot_idx = int(call.data.split("_")[-1])
    user_sessions[call.from_user.id] = {
        "mode": "CONTACTS",
        "step": "WAIT_CONTACT_NAME",
        "slot_idx": slot_idx,
    }
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"*Editing Quick-Select Slot {slot_idx + 1}*\n"
        "Enter the contact name (e.g., `Home`, `Office`, `Mom`):",
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["reminder"])
@bot.message_handler(func=lambda m: m.text == BTN_NEW_REMINDER)
def start_reminder_flow(message):
    if not is_authorized(message):
        return

    contacts = load_quick_contacts()
    user_sessions[message.from_user.id] = {"mode": "REMINDER", "step": "WAIT_NUMBER"}

    markup = InlineKeyboardMarkup(row_width=1)
    for idx, c in enumerate(contacts):
        markup.add(
            InlineKeyboardButton(
                f"{c['name']} - {c['number']}",
                callback_data=f"pick_contact_{idx}",
            )
        )
    markup.add(InlineKeyboardButton("Enter a Custom 10-Digit Number", callback_data="pick_custom_number"))

    bot.reply_to(
        message,
        "*RemindXi - Step 1/4: Select Contact*\n"
        "Choose a quick-select contact below or tap **Enter a Custom 10-Digit Number** (or type the 10-digit number directly):",
        reply_markup=markup,
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("pick_contact_"))
def handle_pick_quick_contact(call):
    if not is_authorized(call):
        return
    idx = int(call.data.split("_")[-1])
    contacts = load_quick_contacts()
    if idx >= len(contacts):
        bot.answer_callback_query(call.id, "Contact slot not found.")
        return

    selected = contacts[idx]
    user_sessions[call.from_user.id] = {
        "mode": "REMINDER",
        "step": "WAIT_DATE",
        "number": selected["number"],
    }
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"Selected: *{selected['name']}* (`{selected['number']}`)\n\n"
        "*RemindXi - Step 2/4: Select Date*\n"
        "Choose a date below or tap **Type Custom Date (`DD/MM/YYYY`)**:",
        reply_markup=build_date_picker_markup(),
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data == "pick_custom_number")
def handle_pick_custom_number(call):
    if not is_authorized(call):
        return
    user_sessions[call.from_user.id] = {"mode": "REMINDER", "step": "WAIT_NUMBER"}
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "Type the **exact 10-digit phone number** (digits only, no spaces or `+91`, e.g., `9876543210`):",
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("pick_date_"))
def handle_pick_date_callback(call):
    if not is_authorized(call):
        return
    session = user_sessions.get(call.from_user.id)
    if not session or session.get("mode") != "REMINDER":
        bot.answer_callback_query(call.id, "Session expired. Tap New Reminder.")
        return

    date_str = call.data[len("pick_date_"):]
    selected_date = parse_user_date(date_str)
    session["selected_date"] = selected_date
    session["step"] = "WAIT_TIME"

    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"Date selected: `{date_str}`\n\n"
        "*RemindXi - Step 3/4: Select Time*\n"
        "Pick a time slot below or tap **Type Custom Time (`HH:MM AM/PM`)**:",
        reply_markup=build_time_picker_markup(selected_date),
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data == "pick_custom_date")
def handle_pick_custom_date_prompt(call):
    if not is_authorized(call):
        return
    session = user_sessions.get(call.from_user.id)
    if not session or session.get("mode") != "REMINDER":
        bot.answer_callback_query(call.id, "Session expired. Tap New Reminder.")
        return

    session["step"] = "WAIT_DATE"
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "Type the date in format `DD/MM/YYYY` (e.g., `05/12/2026`):",
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("pick_time_"))
def handle_pick_time_callback(call):
    if not is_authorized(call):
        return
    session = user_sessions.get(call.from_user.id)
    if not session or session.get("mode") != "REMINDER" or "selected_date" not in session:
        bot.answer_callback_query(call.id, "Session expired. Tap New Reminder.")
        return

    time_str = call.data[len("pick_time_"):]
    selected_time = parse_user_time(time_str)
    requested_dt = datetime.combine(session["selected_date"], selected_time)

    if requested_dt <= datetime.now():
        bot.answer_callback_query(call.id, "That time has already passed.")
        bot.send_message(
            call.message.chat.id,
            "Time error: That slot is in the past. Please pick a future time or type `HH:MM AM/PM`:",
            reply_markup=build_time_picker_markup(session["selected_date"]),
            parse_mode="Markdown",
        )
        return

    final_dt, clashed = resolve_schedule_clash(requested_dt)
    session["run_dt"] = final_dt
    session["shifted_from"] = format_dt(requested_dt) if clashed else None
    session["step"] = "WAIT_AUDIO"

    bot.answer_callback_query(call.id)
    clash_msg = (
        f"Schedule clash detected at `{format_dt(requested_dt)}` - auto-adjusted to **+3 min**: `{format_dt(final_dt)}`\n\n"
        if clashed
        else f"Schedule saved: `{format_dt(final_dt)}`\n\n"
    )
    bot.send_message(
        call.message.chat.id,
        f"{clash_msg}"
        f"*RemindXi - Step 4/4: Record Voice Note (Max {MAX_AUDIO_SECONDS}s)*\n"
        f"Hold the microphone button and record your reminder (up to **{MAX_AUDIO_SECONDS} seconds**):",
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda call: call.data == "pick_custom_time")
def handle_pick_custom_time_prompt(call):
    if not is_authorized(call):
        return
    session = user_sessions.get(call.from_user.id)
    if not session or session.get("mode") != "REMINDER":
        bot.answer_callback_query(call.id, "Session expired. Tap New Reminder.")
        return

    session["step"] = "WAIT_TIME"
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "Type the time in 12-hour format `HH:MM AM/PM` (e.g., `09:30 AM` or `06:45 PM`):",
        parse_mode="Markdown",
    )


@bot.message_handler(content_types=["text"])
def handle_text_steps(message):
    if not is_authorized(message):
        return

    user_id = message.from_user.id
    session = user_sessions.get(user_id)
    text = message.text

    if not session:
        bot.reply_to(
            message,
            "Choose an option from the shortcut menu below:",
            reply_markup=get_main_shortcut_keyboard(),
            parse_mode="Markdown",
        )
        return

    mode = session.get("mode")
    step = session.get("step")

    if mode == "CONTACTS":
        if step == "WAIT_CONTACT_NAME":
            clean_name = text.strip()
            if not clean_name or len(clean_name) > 25:
                bot.reply_to(message, "Error: Enter a valid contact name (1-25 characters).")
                return
            session["contact_name"] = clean_name
            session["step"] = "WAIT_CONTACT_NUMBER"
            bot.reply_to(
                message,
                f"Name set to *{clean_name}*.\n"
                "Now enter the **exact 10-digit mobile number** (no spaces, dashes, or `+91`):",
                parse_mode="Markdown",
            )
            return

        if step == "WAIT_CONTACT_NUMBER":
            if not is_valid_10_digit_number(text):
                bot.reply_to(
                    message,
                    "Error: Invalid number. Must be **strictly 10 digits** with NO spaces, symbols, or country code.\n"
                    "Example: `9876543210`\n\nPlease try again:",
                    parse_mode="Markdown",
                )
                return

            contacts = load_quick_contacts()
            slot_idx = session["slot_idx"]
            new_entry = {"name": session["contact_name"], "number": text}

            if slot_idx < len(contacts):
                contacts[slot_idx] = new_entry
            else:
                contacts.append(new_entry)

            save_quick_contacts(contacts)
            user_sessions.pop(user_id, None)
            bot.reply_to(
                message,
                f"Saved to Quick-Select Slot {min(slot_idx + 1, len(contacts))}:\n"
                f"*{new_entry['name']}* - `{new_entry['number']}`",
                reply_markup=get_main_shortcut_keyboard(),
                parse_mode="Markdown",
            )
            return

    if mode == "REMINDER":
        if step == "WAIT_NUMBER":
            if not is_valid_10_digit_number(text):
                bot.reply_to(
                    message,
                    "Error: Invalid phone number. Enter **strictly 10 digits** with NO spaces, dashes, or `+91`.\n"
                    "Example: `9876543210`\n\nPlease try again:",
                    parse_mode="Markdown",
                )
                return

            session["number"] = text
            session["step"] = "WAIT_DATE"
            bot.reply_to(
                message,
                f"Number saved: `{text}`\n\n"
                "*RemindXi - Step 2/4: Select Date*\n"
                "Choose a date below or type `DD/MM/YYYY`:",
                reply_markup=build_date_picker_markup(),
                parse_mode="Markdown",
            )
            return

        if step == "WAIT_DATE":
            try:
                full_dt = parse_user_datetime(text)
                if full_dt <= datetime.now():
                    bot.reply_to(message, "Time error: The scheduled time must be in the future. Please try again:")
                    return
                final_dt, clashed = resolve_schedule_clash(full_dt)
                session["run_dt"] = final_dt
                session["shifted_from"] = format_dt(full_dt) if clashed else None
                session["step"] = "WAIT_AUDIO"
                bot.reply_to(
                    message,
                    f"Schedule saved: `{format_dt(final_dt)}`\n\n"
                    f"*RemindXi - Step 4/4: Record Voice Note (Max {MAX_AUDIO_SECONDS}s)*\n"
                    f"Hold the microphone button and record your reminder (up to **{MAX_AUDIO_SECONDS} seconds**):",
                    parse_mode="Markdown",
                )
                return
            except ValueError:
                pass

            try:
                selected_date = parse_user_date(text)
            except ValueError:
                bot.reply_to(
                    message,
                    "Format error: Date must be `DD/MM/YYYY` (e.g., `05/12/2026`).\nPlease try again or tap a button above:",
                    parse_mode="Markdown",
                )
                return

            if selected_date < datetime.now().date():
                bot.reply_to(
                    message,
                    "Date error: Cannot select a past date. Enter today or a future date (`DD/MM/YYYY`):",
                    parse_mode="Markdown",
                )
                return

            session["selected_date"] = selected_date
            session["step"] = "WAIT_TIME"
            bot.reply_to(
                message,
                f"Date saved: `{selected_date.strftime(DATE_ONLY_FMT)}`\n\n"
                "*RemindXi - Step 3/4: Select Time*\n"
                "Pick a time slot below or type `HH:MM AM/PM` (e.g., `09:30 AM`):",
                reply_markup=build_time_picker_markup(selected_date),
                parse_mode="Markdown",
            )
            return

        if step == "WAIT_TIME":
            try:
                selected_time = parse_user_time(text)
            except ValueError:
                bot.reply_to(
                    message,
                    "Format error: Time must match `HH:MM AM/PM` (e.g., `09:30 AM` or `06:45 PM`).\nPlease try again:",
                    parse_mode="Markdown",
                )
                return

            requested_dt = datetime.combine(session["selected_date"], selected_time)
            if requested_dt <= datetime.now():
                bot.reply_to(
                    message,
                    "Time error: That time has already passed today. Please enter a future time (`HH:MM AM/PM`):",
                    parse_mode="Markdown",
                )
                return

            final_dt, clashed = resolve_schedule_clash(requested_dt)
            session["run_dt"] = final_dt
            session["shifted_from"] = format_dt(requested_dt) if clashed else None
            session["step"] = "WAIT_AUDIO"

            clash_msg = (
                f"Schedule clash detected at `{format_dt(requested_dt)}` - auto-adjusted to **+3 min**: `{format_dt(final_dt)}`\n\n"
                if clashed
                else f"Schedule saved: `{format_dt(final_dt)}`\n\n"
            )
            bot.reply_to(
                message,
                f"{clash_msg}"
                f"*RemindXi - Step 4/4: Record Voice Note (Max {MAX_AUDIO_SECONDS}s)*\n"
                f"Hold the microphone button and record your reminder (up to **{MAX_AUDIO_SECONDS} seconds**):",
                parse_mode="Markdown",
            )
            return

        if step == "WAIT_AUDIO":
            bot.reply_to(
                message,
                f"Waiting for your voice recording (max **{MAX_AUDIO_SECONDS} seconds**). Hold the microphone icon to record or send `/cancel` to abort.",
                parse_mode="Markdown",
            )


@bot.message_handler(content_types=["voice", "audio"])
def handle_audio_step(message):
    if not is_authorized(message):
        return

    user_id = message.from_user.id
    session = user_sessions.get(user_id)

    if not session or session.get("mode") != "REMINDER" or session.get("step") != "WAIT_AUDIO":
        bot.reply_to(
            message,
            "Please tap **New Reminder** (`/reminder`) and select the contact, date, and time before sending the audio.",
            reply_markup=get_main_shortcut_keyboard(),
            parse_mode="Markdown",
        )
        return

    file_obj = message.voice or message.audio
    duration_sec = getattr(file_obj, "duration", 0) or 0
    if duration_sec > MAX_AUDIO_SECONDS:
        bot.reply_to(
            message,
            f"Duration error: Your voice note is **{duration_sec} seconds** long, which exceeds the **{MAX_AUDIO_SECONDS}-second** limit.\n\n"
            f"Please record a shorter message (up to **{MAX_AUDIO_SECONDS} seconds**) and send it now:",
            parse_mode="Markdown",
        )
        return

    target_number = session["number"]
    run_dt = session["run_dt"]
    shifted_from = session.get("shifted_from")

    run_dt, extra_clash = resolve_schedule_clash(run_dt)
    if extra_clash and not shifted_from:
        shifted_from = format_dt(session["run_dt"])

    file_info = bot.get_file(file_obj.file_id)
    downloaded_bytes = bot.download_file(file_info.file_path)

    job_id = uuid.uuid4().hex[:8]
    ogg_path = os.path.join(RECORDINGS_DIR, f"{job_id}.ogg")
    wav_path = os.path.join(RECORDINGS_DIR, f"{job_id}.wav")

    with open(ogg_path, "wb") as f:
        f.write(downloaded_bytes)

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", ogg_path,
            "-af", "silenceremove=start_periods=1:start_duration=0.1:start_threshold=-45dB",
            "-t", str(MAX_AUDIO_SECONDS),
            "-ar", "16000", "-ac", "1", wav_path,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    os.remove(ogg_path)

    task_id = f"RemindXi_{job_id}"
    res = register_windows_task(task_id, run_dt, target_number, wav_path, attempt=1)
    user_sessions.pop(user_id, None)

    if res.returncode == 0:
        append_reminder_to_csv(task_id, run_dt, target_number, wav_path, attempt=1, status="SCHEDULED")
        shift_note = (
            f"\n- **Adjusted From:** `{shifted_from}` (+3 min clash resolution)"
            if shifted_from
            else ""
        )
        bot.reply_to(
            message,
            f"*RemindXi* - Reminder scheduled & logged!\n"
            f"- **To:** `{get_contact_label(target_number)}`\n"
            f"- **Time:** `{format_dt(run_dt)}`{shift_note}\n"
            f"- **Duration:** `{duration_sec}s`\n"
            f"- **Task ID:** `{task_id}`",
            reply_markup=get_main_shortcut_keyboard(),
            parse_mode="Markdown",
        )
    else:
        bot.reply_to(
            message,
            f"Failed to schedule Windows task:\n`{res.stderr}`",
            reply_markup=get_main_shortcut_keyboard(),
            parse_mode="Markdown",
        )


ensure_storage_exists()
register_bot_shortcut_menu()
threading.Thread(target=recover_missed_calls_worker, daemon=True).start()
bot.infinity_polling()
