"""
System: RemindXi - Automated Jio VoIP Voice Reminder System
Author: Fohimuddin Ahmed
Module: handle_call_end.py (Final Telegram Completion Receipt, Outage Detection & Retry Engine)
"""

import json
import os
import sys
from datetime import datetime, timedelta
from scheduler_utils import (
    ACTIVE_CALL_META,
    CLASH_BUFFER_MINUTES,
    MAX_RETRIES,
    append_reminder_to_csv,
    check_network_and_jio_ready,
    format_dt,
    format_ts,
    get_contact_label,
    register_windows_task,
    resolve_schedule_clash,
    send_telegram_alert,
    update_task_status_in_csv,
)


def main():
    if not os.path.exists(ACTIVE_CALL_META):
        sys.exit(0)

    try:
        with open(ACTIVE_CALL_META, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        sys.exit(0)

    try:
        os.remove(ACTIVE_CALL_META)
    except OSError:
        pass

    task_id = meta.get("task_id")
    target_number = meta.get("number")
    wav_path = meta.get("wav_path")
    attempt = int(meta.get("attempt", 1))
    answered = bool(meta.get("answered", False))
    answered_at = meta.get("answered_at", "N/A")
    ended_at = format_ts(datetime.now())

    if answered:
        update_task_status_in_csv(task_id, "COMPLETED")
        send_telegram_alert(
            f"*RemindXi* - Reminder call completed & logged!\n"
            f"- **To:** `{get_contact_label(target_number)}`\n"
            f"- **Answered At:** `{answered_at}`\n"
            f"- **Ended At:** `{ended_at}`\n"
            f"- **Attempt:** `{attempt}`\n"
            f"- **Status:** `COMPLETED`"
        )
        sys.exit(0)

    ready, _ = check_network_and_jio_ready()
    if not ready:
        update_task_status_in_csv(task_id, "MISSED_OFFLINE")
        sys.exit(0)

    retry_number = attempt
    if retry_number <= MAX_RETRIES:
        update_task_status_in_csv(task_id, f"UNANSWERED_ATTEMPT_{attempt}")

        base_retry_dt = (datetime.now() + timedelta(minutes=CLASH_BUFFER_MINUTES)).replace(second=0, microsecond=0)
        final_retry_dt, clashed = resolve_schedule_clash(base_retry_dt)

        base_task_id = task_id.split("_retry")[0]
        new_task_id = f"{base_task_id}_retry{retry_number}"
        next_attempt = attempt + 1

        res = register_windows_task(new_task_id, final_retry_dt, target_number, wav_path, attempt=next_attempt)
        if res.returncode == 0:
            append_reminder_to_csv(
                new_task_id,
                final_retry_dt,
                target_number,
                wav_path,
                attempt=next_attempt,
                status="RETRY_SCHEDULED",
            )
            clash_note = (
                f" (shifted from `{base_retry_dt.strftime('%I:%M %p')}` to avoid a reminder clash)"
                if clashed
                else ""
            )
            send_telegram_alert(
                f"*RemindXi* - Call to `{get_contact_label(target_number)}` was unanswered (Attempt {attempt}/{MAX_RETRIES + 1}).\n"
                f"Rescheduled **Retry {retry_number}/{MAX_RETRIES}** for `{format_dt(final_retry_dt)}`{clash_note}."
            )
        else:
            send_telegram_alert(f"*RemindXi* - Call unanswered, but failed to schedule retry task:\n`{res.stderr}`")
    else:
        update_task_status_in_csv(task_id, "UNANSWERED_FINAL")
        send_telegram_alert(
            f"*RemindXi* - Call to `{get_contact_label(target_number)}` remained unanswered after all {MAX_RETRIES + 1} attempts. No further retries scheduled."
        )


if __name__ == "__main__":
    main()
