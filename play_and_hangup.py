"""
System: RemindXi - Automated Jio VoIP Voice Reminder System
Author: Fohimuddin Ahmed
Module: play_and_hangup.py (On-Call-Connected Low-Latency Virtual Audio Playback & Hangup)
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime
import sounddevice as sd
import soundfile as sf
from scheduler_utils import (
    ACTIVE_CALL_META,
    CABLE_INPUT_DEVICE_ID,
    RUSTONE_EXE,
    format_ts,
)


def main():
    if not os.path.exists(ACTIVE_CALL_META):
        sys.exit(0)

    try:
        with open(ACTIVE_CALL_META, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        sys.exit(0)

    wav_path = meta.get("wav_path")
    if not wav_path or not os.path.exists(wav_path):
        sys.exit(0)

    data, samplerate = sf.read(wav_path, dtype="float32")

    meta["answered"] = True
    meta["answered_at"] = format_ts(datetime.now())
    with open(ACTIVE_CALL_META, "w", encoding="utf-8") as f:
        json.dump(meta, f)

    time.sleep(0.15)

    for idx in range(2):
        sd.play(data, samplerate=samplerate, device=CABLE_INPUT_DEVICE_ID)
        sd.wait()
        if idx == 0:
            time.sleep(0.3)

    subprocess.run([RUSTONE_EXE, "/hangupall"], check=False, creationflags=subprocess.CREATE_NO_WINDOW)


if __name__ == "__main__":
    main()
