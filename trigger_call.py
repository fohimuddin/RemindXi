"""
System: RemindXi - Automated Jio VoIP Voice Reminder System
Author: Fohimuddin Ahmed
Module: trigger_call.py (Pre-Call Connectivity Check & Outbound SIP Dialer with Jio '0' Prefix)
"""

import json
import subprocess
import sys
import time
from scheduler_utils import (
    ACTIVE_CALL_META,
    RUSTONE_EXE,
    SIP_DOMAIN,
    check_network_and_jio_ready,
    update_task_status_in_csv,
)


def main():
    if len(sys.argv) < 5:
        sys.exit(1)

    task_id = sys.argv[1]
    target_number = sys.argv[2].strip()
    wav_path = sys.argv[3]
    attempt = int(sys.argv[4])

    ready, _ = check_network_and_jio_ready()
    if not ready:
        update_task_status_in_csv(task_id, "MISSED_OFFLINE")
        sys.exit(0)

    with open(ACTIVE_CALL_META, "w", encoding="utf-8") as f:
        json.dump({
            "task_id": task_id,
            "number": target_number,
            "wav_path": wav_path,
            "attempt": attempt,
            "answered": False,
        }, f)

    subprocess.Popen([RUSTONE_EXE], creationflags=subprocess.DETACHED_PROCESS)
    time.sleep(4)

    # Automatically prepend '0' to a 10-digit number for JioFiber / JioAirFiber SIP dialing
    dial_number = f"0{target_number}" if len(target_number) == 10 and not target_number.startswith("0") else target_number
    sip_uri = f"sip:{dial_number}@{SIP_DOMAIN}"
    subprocess.run([RUSTONE_EXE, sip_uri], check=False, creationflags=subprocess.CREATE_NO_WINDOW)


if __name__ == "__main__":
    main()
