#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
دوا — Dawa
==========

A Windows medicine reminder built for blind and keyboard-only users.

- Speaks every reminder in Egyptian Arabic through the Windows speech engine (SAPI).
- Shows a real Windows dialog for each dose: yes = taken, no = remind me again later.
- Keyboard-only console menu: no mouse, no colors, no icons needed.
- Tracks what was taken, how many tablets are left, and warns before a box runs out.
- Reminds only about medicines that have a time; medicines still waiting for the
  doctor's dose are listed separately and never reminded.

Run it:
    python dawa.py              open the menu
    python dawa.py --today      today's doses
    python dawa.py --next       the next dose and how long until it
    python dawa.py --daemon     run the reminder in the background (used at startup)
    python dawa.py --stock      stock and run-out dates
    python dawa.py --doctor     duplicates and medicines waiting for a dose

Data lives next to this file in the `data` folder:
    data/schedule.json   the medicines, doses and times (edit it, or use the menu)
    data/state.json      what was taken, snoozes, stock left
    data/log.jsonl       a permanent log of every answer, one line per event

License: MIT
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

APP_NAME = "دوا"
APP_NAME_EN = "Dawa"
VERSION = "1.1.0"

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DAWA_DATA_DIR") or (BASE_DIR / "data"))
SCHEDULE_FILE = DATA_DIR / "schedule.json"
STATE_FILE = DATA_DIR / "state.json"
LOG_FILE = DATA_DIR / "log.jsonl"

IS_WINDOWS = os.name == "nt"

# How long after its time a dose still counts as "due" (minutes).
DEFAULT_WINDOW_MINUTES = 90
# How long "remind me again later" waits (minutes).
DEFAULT_SNOOZE_MINUTES = 10
# Keep this many days of dose history.
HISTORY_DAYS = 180


# ---------------------------------------------------------------------------
# Version
# ---------------------------------------------------------------------------

def version_spoken() -> str:
    """The version the way it is said out loud: «دوا، النسخة واحد نقطة واحد نقطة صفر»."""
    return "%s، النسخة %s" % (APP_NAME, " نقطة ".join(VERSION.split(".")))


def version_answer() -> str:
    """The answer to «إيه نسختك» — printed and spoken."""
    return "النسخة %s من برنامج %s. النسخة اللي على الجهاز دي هي أحدث نسخة." % (VERSION, APP_NAME)


# ---------------------------------------------------------------------------
# Arabic helpers
# ---------------------------------------------------------------------------

HOUR_WORDS = {
    0: "اتناشر", 1: "واحدة", 2: "اتنين", 3: "تلاتة", 4: "أربعة", 5: "خمسة",
    6: "ستة", 7: "سبعة", 8: "تمانية", 9: "تسعة", 10: "عشرة", 11: "حداشر",
    12: "اتناشر",
}

PART_WORDS = {
    0: "",
    15: " والربع",
    30: " ونص",
    45: " إلا ربع",
}


def arabic_time(hhmm: str) -> str:
    """'08:30' -> 'تمانية ونص الصبح'. Spoken-friendly, Egyptian dialect."""
    try:
        hours, minutes = hhmm.split(":")[:2]
        hour = int(hours)
        minute = int(minutes)
    except (ValueError, AttributeError):
        return hhmm

    period = "الصبح"
    display_hour = hour
    if hour == 12:
        period = "بعد الضهر"
        display_hour = 12
    elif 13 <= hour <= 16:
        period = "بعد الضهر"
        display_hour = hour - 12
    elif 17 <= hour <= 19:
        period = "بالليل"
        display_hour = hour - 12
    elif hour >= 20 or hour == 0:
        period = "بالليل"
        display_hour = hour - 12 if hour >= 20 else 12
    elif hour < 5:
        period = "بالليل"

    word = HOUR_WORDS.get(display_hour, str(display_hour))
    part = PART_WORDS.get(minute)
    if part is None:
        part = " و%d دقيقة" % minute
    if minute == 45:
        # "تسعة إلا ربع" reads better than "تمانية إلا ربع" at :45 of hour 8
        word = HOUR_WORDS.get((display_hour % 12) + 1, str(display_hour))
    return "%s%s %s" % (word, part, period)


def arabic_duration(minutes: float) -> str:
    """A friendly 'in 20 minutes' / 'in 3 hours'."""
    minutes = int(round(minutes))
    if minutes < 1:
        return "دلوقتي"
    if minutes < 60:
        if minutes == 1:
            return "بعد دقيقة"
        if minutes == 2:
            return "بعد دقيقتين"
        return "بعد %d دقيقة" % minutes
    hours, rest = divmod(minutes, 60)
    hour_word = {1: "ساعة", 2: "ساعتين"}.get(hours, "%d ساعة" % hours)
    if rest == 0:
        return "بعد " + hour_word
    return "بعد %s و%d دقيقة" % (hour_word, rest)


def arabic_days(days: int) -> str:
    """'10 أيام' / 'يومين' / 'يوم واحد' — reads naturally in speech."""
    if days <= 0:
        return "خلص"
    if days == 1:
        return "يوم واحد"
    if days == 2:
        return "يومين"
    if 3 <= days <= 10:
        return "%d أيام" % days
    return "%d يوم" % days


# ---------------------------------------------------------------------------
# Speech and dialogs
# ---------------------------------------------------------------------------

POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try { [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}
$text = [Console]::In.ReadToEnd()
if (-not $text) { exit 0 }
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $arabic = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'ar*' } | Select-Object -First 1
  if ($arabic) { $synth.SelectVoice($arabic.VoiceInfo.Name) }
} catch {}
try { $synth.Rate = -1 } catch {}
$synth.Speak($text)
"""


class Speaker:
    """Speaks through the Windows speech engine; falls back to plain output."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.engine = "none"
        if not enabled:
            return
        if IS_WINDOWS and shutil.which("powershell"):
            self.engine = "sapi"
        elif shutil.which("say"):
            self.engine = "say"
        elif shutil.which("spd-say"):
            self.engine = "spd-say"

    def say(self, text: str) -> None:
        if not self.enabled or not text:
            return
        try:
            if self.engine == "sapi":
                subprocess.run(
                    [
                        "powershell", "-NoProfile", "-NonInteractive",
                        "-ExecutionPolicy", "Bypass", "-Command", POWERSHELL_SCRIPT,
                    ],
                    input=text.encode("utf-8"),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=180,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0,
                )
            elif self.engine == "say":
                subprocess.run(["say", text], timeout=180)
            elif self.engine == "spd-say":
                subprocess.run(["spd-say", "-w", text], timeout=180)
        except Exception:
            # Speech must never break the app.
            pass

    def say_async(self, text: str) -> None:
        """Speak without blocking the reminder loop."""
        if not self.enabled or not text:
            return
        try:
            import threading

            threading.Thread(target=self.say, args=(text,), daemon=True).start()
        except Exception:
            pass


MB_OK = 0x00000000
MB_YESNO = 0x00000004
MB_ICONINFORMATION = 0x00000040
MB_ICONWARNING = 0x00000030
MB_TOPMOST = 0x00040000
MB_SETFOREGROUND = 0x00010000
MB_RTLREADING = 0x00100000
MB_RIGHT = 0x00080000

IDYES = 6


def ask_dialog(
    text: str,
    title: str = APP_NAME,
    yes_no: bool = False,
    timeout_seconds: Optional[int] = None,
) -> bool:
    """Show a Windows message box. Returns True for yes/OK.

    With a timeout the box closes itself (an unanswered reminder must never
    block the doses that come after it). A timeout counts as "no".
    """
    if IS_WINDOWS:
        try:
            import ctypes

            flags = MB_TOPMOST | MB_SETFOREGROUND | MB_RTLREADING | MB_RIGHT | MB_ICONINFORMATION
            flags |= MB_YESNO if yes_no else MB_OK
            user32 = ctypes.windll.user32
            if timeout_seconds:
                try:
                    result = user32.MessageBoxTimeoutW(
                        None, text, title, flags, 0, int(timeout_seconds) * 1000
                    )
                except Exception:
                    result = user32.MessageBoxW(None, text, title, flags)
            else:
                result = user32.MessageBoxW(None, text, title, flags)
            return result == IDYES
        except Exception:
            pass
    # Non-Windows or if the dialog failed: ask on the console.
    print("\n%s\n%s" % (title, text))
    if not yes_no:
        try:
            input("اضغط Enter للمتابعة... ")
        except EOFError:
            pass
        return True
    try:
        answer = input("نعم / لا: ").strip().lower()
    except EOFError:
        return False
    return answer in ("نعم", "ن", "y", "yes", "1")


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Occurrence:
    """One dose of one medicine at one time."""

    med_id: str
    med_name: str
    dose: str
    when: dt.datetime
    slot: str = ""

    @property
    def key(self) -> str:
        return "%s|%s|%s" % (self.when.strftime("%Y-%m-%d"), self.med_id, self.when.strftime("%H:%M"))

    @property
    def clock(self) -> str:
        return self.when.strftime("%H:%M")


def _parse_time(value: str) -> dt.time:
    value = value.strip()
    if ":" in value:
        hours, minutes = value.split(":")[:2]
        return dt.time(int(hours), int(minutes))
    if len(value) == 4 and value.isdigit():
        return dt.time(int(value[:2]), int(value[2:]))
    raise ValueError("وقت غير مفهوم: %r (اكتبه زي 08:30)" % value)


def _normalise_times(med: Dict[str, Any], slots: Dict[str, str]) -> List[str]:
    """The clock times of one medicine, resolved from slots or explicit times."""
    times: List[str] = []
    if med.get("slot"):
        slot_time = slots.get(str(med["slot"]))
        if slot_time:
            times.append(str(slot_time))
    for item in med.get("times") or []:
        times.append(str(item))
    cleaned: List[str] = []
    for item in times:
        try:
            cleaned.append(_parse_time(item).strftime("%H:%M"))
        except ValueError:
            continue
    # remove duplicates, keep order
    seen = set()
    result = []
    for item in sorted(cleaned):
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def ensure_data() -> None:
    """First run: copy the bundled schedule into the data folder.

    Uses schedule.json when it ships with the program, otherwise the
    schedule.example.json that the public repository carries.
    """
    if SCHEDULE_FILE.exists():
        return
    for name in ("schedule.json", "schedule.example.json"):
        bundled = BASE_DIR / name
        if bundled.exists() and bundled.resolve() != SCHEDULE_FILE.resolve():
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(bundled, SCHEDULE_FILE)
            return


def load_schedule(path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path or SCHEDULE_FILE)
    if not path.exists():
        ensure_data()
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data.setdefault("slots", {})
    data.setdefault("meds", [])
    data.setdefault("settings", {})
    return data


def save_schedule(data: Dict[str, Any], path: Optional[Path] = None) -> None:
    path = Path(path or SCHEDULE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    tmp.replace(path)


def load_state(path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path or STATE_FILE)
    if not path.exists():
        return {"version": 1, "doses": {}, "refill_alerts": {}}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (ValueError, OSError):
        state = {}
    state.setdefault("doses", {})
    state.setdefault("refill_alerts", {})
    return state


def save_state(state: Dict[str, Any], path: Optional[Path] = None) -> None:
    path = Path(path or STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    cutoff = (dt.date.today() - dt.timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
    state["doses"] = {
        key: value for key, value in state["doses"].items() if key[:10] >= cutoff
    }
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
    tmp.replace(path)


def append_log(record: Dict[str, Any], path: Optional[Path] = None) -> None:
    path = Path(path or LOG_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = dict(record)
    record.setdefault("ts", dt.datetime.now().isoformat(timespec="seconds"))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def active_meds(schedule: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [med for med in schedule.get("meds", []) if med.get("status", "active") == "active"]


def other_meds(schedule: Dict[str, Any], status: str) -> List[Dict[str, Any]]:
    return [med for med in schedule.get("meds", []) if med.get("status") == status]


def occurrences_for_date(schedule: Dict[str, Any], day: dt.date) -> List[Occurrence]:
    """Every dose scheduled on one day, in time order."""
    slots = schedule.get("slots", {})
    result: List[Occurrence] = []
    for med in active_meds(schedule):
        for clock in _normalise_times(med, slots):
            when = dt.datetime.combine(day, _parse_time(clock))
            result.append(
                Occurrence(
                    med_id=str(med.get("id") or med.get("name")),
                    med_name=str(med.get("name", "")),
                    dose=str(med.get("dose", "قرص")),
                    when=when,
                    slot=str(med.get("slot", "")),
                )
            )
    result.sort(key=lambda occ: occ.when)
    return result


def due_occurrences(
    schedule: Dict[str, Any],
    state: Dict[str, Any],
    now: Optional[dt.datetime] = None,
    window_minutes: Optional[int] = None,
) -> List[Occurrence]:
    """Doses that are due right now and still unanswered."""
    now = now or dt.datetime.now()
    if window_minutes is None:
        window_minutes = int(
            schedule.get("settings", {}).get("window_minutes", DEFAULT_WINDOW_MINUTES)
        )
    candidates = occurrences_for_date(schedule, now.date())
    if now.hour < 4:  # a late-evening dose can still be due after midnight
        candidates = occurrences_for_date(schedule, now.date() - dt.timedelta(days=1)) + candidates
    due: List[Occurrence] = []
    for occ in candidates:
        answer = state["doses"].get(occ.key, {})
        if answer.get("status") in ("taken", "skipped"):
            continue
        snooze_until = answer.get("snooze_until")
        if snooze_until:
            try:
                if dt.datetime.fromisoformat(snooze_until) > now:
                    continue
            except ValueError:
                pass
        age = (now - occ.when).total_seconds() / 60.0
        if 0 <= age <= window_minutes:
            due.append(occ)
    return due


def next_occurrence(
    schedule: Dict[str, Any], state: Dict[str, Any], now: Optional[dt.datetime] = None
) -> Optional[Occurrence]:
    """The next dose that is still ahead of us (today or tomorrow)."""
    now = now or dt.datetime.now()
    for day in (now.date(), now.date() + dt.timedelta(days=1), now.date() + dt.timedelta(days=2)):
        for occ in occurrences_for_date(schedule, day):
            if occ.when <= now:
                continue
            answer = state["doses"].get(occ.key, {})
            if answer.get("status") in ("taken", "skipped"):
                continue
            return occ
    return None


def mark_dose(
    schedule: Dict[str, Any],
    state: Dict[str, Any],
    occ: Occurrence,
    status: str,
    now: Optional[dt.datetime] = None,
) -> None:
    """Record an answer for one dose and adjust the stock."""
    now = now or dt.datetime.now()
    entry = state["doses"].setdefault(occ.key, {})
    entry["status"] = status
    entry["ts"] = now.isoformat(timespec="seconds")
    entry.pop("snooze_until", None)

    if status == "taken":
        for med in schedule.get("meds", []):
            if str(med.get("id") or med.get("name")) != occ.med_id:
                continue
            per_dose = int(med.get("pills_per_dose", 1))
            left = med.get("pills_left")
            if isinstance(left, (int, float)):
                med["pills_left"] = max(0, int(left) - per_dose)
            break
        save_schedule(schedule)
    append_log(
        {
            "event": status,
            "med_id": occ.med_id,
            "med": occ.med_name,
            "time": occ.clock,
            "date": occ.when.strftime("%Y-%m-%d"),
        }
    )


def snooze_dose(
    state: Dict[str, Any],
    occ: Occurrence,
    minutes: int = DEFAULT_SNOOZE_MINUTES,
    now: Optional[dt.datetime] = None,
) -> dt.datetime:
    now = now or dt.datetime.now()
    until = now + dt.timedelta(minutes=minutes)
    entry = state["doses"].setdefault(occ.key, {})
    entry["status"] = "snoozed"
    entry["snooze_until"] = until.isoformat(timespec="seconds")
    append_log({"event": "snoozed", "med_id": occ.med_id, "minutes": minutes})
    return until


def doses_per_day(med: Dict[str, Any], slots: Dict[str, str]) -> int:
    times = _normalise_times(med, slots)
    return max(1, len(times))


def days_left(med: Dict[str, Any], slots: Dict[str, str]) -> Optional[float]:
    left = med.get("pills_left")
    if not isinstance(left, (int, float)):
        return None
    per_day = doses_per_day(med, slots) * int(med.get("pills_per_dose", 1))
    if per_day <= 0:
        return None
    return float(left) / per_day


def run_out_date(med: Dict[str, Any], slots: Dict[str, str], today: Optional[dt.date] = None) -> Optional[dt.date]:
    remaining = days_left(med, slots)
    if remaining is None:
        return None
    today = today or dt.date.today()
    return today + dt.timedelta(days=int(remaining))


def refill_alerts(schedule: Dict[str, Any], today: Optional[dt.date] = None) -> List[Tuple[Dict[str, Any], float, dt.date]]:
    """Medicines that will run out within their alert window."""
    today = today or dt.date.today()
    slots = schedule.get("slots", {})
    alerts = []
    for med in active_meds(schedule):
        remaining = days_left(med, slots)
        if remaining is None:
            continue
        window = int(med.get("refill_alert_days", schedule.get("settings", {}).get("refill_alert_days", 5)))
        if remaining <= window:
            run_out = today + dt.timedelta(days=int(remaining))
            alerts.append((med, remaining, run_out))
    alerts.sort(key=lambda item: item[1])
    return alerts


# ---------------------------------------------------------------------------
# Reminder
# ---------------------------------------------------------------------------

def reminder_text(occ: Occurrence, patient: str = "") -> str:
    who = ("%s، " % patient) if patient else ""
    return "%sوقت دوا: %s، %s. الساعة %s." % (
        who,
        occ.med_name,
        occ.dose,
        arabic_time(occ.clock),
    )


def remind(
    schedule: Dict[str, Any],
    state: Dict[str, Any],
    occ: Occurrence,
    speaker: Speaker,
    dialog: bool = True,
) -> str:
    """Speak and show one reminder. Returns 'taken', 'snoozed' or 'skipped'."""
    text = reminder_text(occ, str(schedule.get("patient") or ""))
    speaker.say(text)
    timeout = int(schedule.get("settings", {}).get("dialog_timeout_minutes", 10)) * 60
    answered = (
        ask_dialog(
            "%s\n\n%s\n\nنعم = أخدت الدوا\nلا = فكرني تاني بعد شوية" % (text, occ.med_name),
            title="%s — %s" % (APP_NAME, occ.med_name),
            yes_no=True,
            timeout_seconds=timeout,
        )
        if dialog
        else False
    )

    if answered:
        mark_dose(schedule, state, occ, "taken")
        save_state(state)
        speaker.say("تمام. سجلت إنك أخدت %s." % occ.med_name)
        return "taken"

    minutes = int(schedule.get("settings", {}).get("snooze_minutes", DEFAULT_SNOOZE_MINUTES))
    until = snooze_dose(state, occ, minutes)
    save_state(state)
    speaker.say("ماشي، هفكرك تاني %s." % arabic_duration(minutes))
    return "snoozed"


def daemon_loop(
    schedule_path: Optional[Path] = None,
    interval_seconds: int = 20,
    dialog: bool = True,
) -> None:
    """The background reminder loop."""
    speaker = Speaker(enabled=True)
    speaker.say(version_spoken())
    announced_refills: Dict[str, str] = {}
    while True:
        try:
            schedule = load_schedule(schedule_path)
            state = load_state()
            now = dt.datetime.now()

            # refill warning once a day per medicine
            today_key = now.strftime("%Y-%m-%d")
            for med, remaining, run_out in refill_alerts(schedule):
                med_id = str(med.get("id") or med.get("name"))
                if announced_refills.get(med_id) == today_key:
                    continue
                announced_refills[med_id] = today_key
                days = int(remaining)
                speaker.say(
                    "تنبيه: %s خلاص هيخلص. باقي حوالي %d يوم. اطلب العلبة الجديدة."
                    % (med.get("name", ""), days)
                )
                append_log({"event": "refill_alert", "med_id": med_id, "days_left": days})

            for occ in due_occurrences(schedule, state, now):
                remind(schedule, state, occ, speaker, dialog=dialog)
        except KeyboardInterrupt:
            return
        except Exception as error:  # keep the reminder alive whatever happens
            append_log({"event": "error", "error": repr(error)})
        time.sleep(interval_seconds)


# ---------------------------------------------------------------------------
# Text output
# ---------------------------------------------------------------------------

def format_occurrence(occ: Occurrence) -> str:
    return "%s — %s (%s)" % (occ.clock, occ.med_name, occ.dose)


def print_today(schedule: Dict[str, Any], state: Dict[str, Any], now: Optional[dt.datetime] = None) -> str:
    now = now or dt.datetime.now()
    occurrences = occurrences_for_date(schedule, now.date())
    lines = ["أدوية النهاردة، %s:" % now.strftime("%d/%m/%Y")]
    if not occurrences:
        lines.append("مفيش أدوية متسجلة النهاردة.")
    for occ in occurrences:
        answer = state["doses"].get(occ.key, {})
        status = answer.get("status")
        mark = "✓ أخدته" if status == "taken" else ("— تخطيته" if status == "skipped" else "لسه")
        lines.append("%s — %s — %s" % (occ.clock, occ.med_name, mark))
    return "\n".join(lines)


def print_next(schedule: Dict[str, Any], state: Dict[str, Any], now: Optional[dt.datetime] = None) -> str:
    now = now or dt.datetime.now()
    occ = next_occurrence(schedule, state, now)
    if not occ:
        return "مفيش دوا جاي في اليومين الجايين."
    minutes = (occ.when - now).total_seconds() / 60.0
    return "الدوا الجاي: %s الساعة %s، %s." % (
        occ.med_name,
        arabic_time(occ.clock),
        arabic_duration(minutes),
    )


def print_stock(schedule: Dict[str, Any], today: Optional[dt.date] = None) -> str:
    today = today or dt.date.today()
    slots = schedule.get("slots", {})
    lines = ["المخزون:"]
    for med in active_meds(schedule):
        remaining = days_left(med, slots)
        left = med.get("pills_left")
        if remaining is None:
            lines.append("%s — مفيش بيانات مخزون" % med.get("name", ""))
            continue
        run_out = today + dt.timedelta(days=int(remaining))
        lines.append(
            "%s — باقي %s قرص — يكفي %s — يخلص حوالي %s"
            % (med.get("name", ""), left, arabic_days(int(remaining)), run_out.strftime("%d/%m"))
        )
    alerts = refill_alerts(schedule, today)
    if alerts:
        lines.append("")
        lines.append("محتاج طلب:")
        for med, remaining, run_out in alerts:
            lines.append("• %s — يخلص %s" % (med.get("name", ""), run_out.strftime("%d/%m")))
    return "\n".join(lines)


def print_doctor(schedule: Dict[str, Any]) -> str:
    lines: List[str] = []
    proposed = [
        med for med in active_meds(schedule) if str(med.get("source", "")).startswith("مقترح")
    ]
    if proposed:
        lines.append("أدوية مواعيدها مقترحة ومحتاجة تأكيد من الدكتور (البرنامج بينبه عليها):")
        for med in proposed:
            lines.append("• %s — %s" % (med.get("name", ""), med.get("source", "")))
        lines.append("")
    waiting = other_meds(schedule, "needs_doctor")
    if waiting:
        lines.append("أدوية مستنية جرعة أو ميعاد من الدكتور (مش بفكرك بيها):")
        for med in waiting:
            lines.append("• %s — %s" % (med.get("name", ""), med.get("note", "")))
        lines.append("")
    substitutes = other_meds(schedule, "substitute")
    if substitutes:
        lines.append("أدوية مكررة أو بديلة (مش بفكرك بيها):")
        for med in substitutes:
            lines.append("• %s — %s" % (med.get("name", ""), med.get("note", "")))
    if not lines:
        lines.append("مفيش حاجة محتاجة رأي الدكتور.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Menu
# ---------------------------------------------------------------------------

MENU = """
{line}
دوا — منبه الأدوية — الإصدار {version}
{line}
1) أدوية النهاردة
2) الدوا الجاي
3) سجل إني أخدت دوا
4) المخزون وامتى العلبة تخلص
5) الأدوية المكررة والمستنية الدكتور
6) أعدل مواعيد الوجبات
7) شغل المنبه في الخلفية
0) خروج

اكتب «إيه نسختك» في أي وقت وأنا أقولك النسخة.
""".strip()


def _pick_med(schedule: Dict[str, Any], speaker: Speaker) -> Optional[Dict[str, Any]]:
    meds = active_meds(schedule)
    if not meds:
        print("مفيش أدوية.")
        return None
    print("\nاختار رقم الدواء:")
    for index, med in enumerate(meds, start=1):
        print("%d) %s — %s" % (index, med.get("name", ""), med.get("dose", "")))
    try:
        choice = input("الرقم: ").strip()
    except EOFError:
        return None
    if not choice.isdigit() or not (1 <= int(choice) <= len(meds)):
        print("رقم غير صحيح.")
        return None
    return meds[int(choice) - 1]


def mark_from_menu(schedule: Dict[str, Any], state: Dict[str, Any], speaker: Speaker) -> None:
    now = dt.datetime.now()
    pending = [
        occ
        for occ in occurrences_for_date(schedule, now.date())
        if state["doses"].get(occ.key, {}).get("status") not in ("taken", "skipped")
    ]
    if not pending:
        message = "كل أدوية النهاردة متسجلة."
        print(message)
        speaker.say(message)
        return
    print("\nأدوية لسه محتاجة تسجيل:")
    for index, occ in enumerate(pending, start=1):
        print("%d) %s — %s" % (index, occ.clock, occ.med_name))
    try:
        choice = input("رقم الدواء اللي أخدته (Enter للرجوع): ").strip()
    except EOFError:
        return
    if not choice:
        return
    if not choice.isdigit() or not (1 <= int(choice) <= len(pending)):
        print("رقم غير صحيح.")
        return
    occ = pending[int(choice) - 1]
    mark_dose(schedule, state, occ, "taken", now)
    save_state(state)
    message = "تمام. سجلت %s الساعة %s." % (occ.med_name, occ.clock)
    print(message)
    speaker.say(message)


def edit_slots(schedule: Dict[str, Any], speaker: Speaker) -> None:
    slots = schedule.get("slots", {})
    labels = {
        "breakfast": "بعد الفطار",
        "lunch": "بعد الغدا",
        "dinner": "بعد العشا",
        "morning": "الصبح",
    }
    keys = [key for key in slots if key in labels] or list(slots)
    if not keys:
        print("مفيش مواعيد وجبات متسجلة.")
        return
    print("\nمواعيد الوجبات الحالية:")
    for index, key in enumerate(keys, start=1):
        print("%d) %s — %s" % (index, labels.get(key, key), slots[key]))
    try:
        choice = input("رقم الميعاد اللي عايز تغيره (Enter للرجوع): ").strip()
    except EOFError:
        return
    if not choice:
        return
    if not choice.isdigit() or not (1 <= int(choice) <= len(keys)):
        print("رقم غير صحيح.")
        return
    key = keys[int(choice) - 1]
    try:
        value = input("الميعاد الجديد بصيغة 24 ساعة زي 08:30: ").strip()
        parsed = _parse_time(value).strftime("%H:%M")
    except (EOFError, ValueError):
        print("ميعاد غير مفهوم.")
        return
    slots[key] = parsed
    schedule["slots"] = slots
    save_schedule(schedule)
    message = "تم. %s بقى %s." % (labels.get(key, key), arabic_time(parsed))
    print(message)
    speaker.say(message)


def menu(schedule_path: Optional[Path] = None) -> None:
    speaker = Speaker(enabled=True)
    greeting = version_spoken() + ". اختار رقم من القايمة."
    print(greeting)
    speaker.say(greeting)
    while True:
        schedule = load_schedule(schedule_path)
        state = load_state()
        print("\n" + MENU.format(line="=" * 40, version=VERSION))
        try:
            choice = input("اختار رقم: ").strip()
        except EOFError:
            return
        if choice == "1":
            text = print_today(schedule, state)
            print("\n" + text)
            speaker.say(text)
        elif choice == "2":
            text = print_next(schedule, state)
            print("\n" + text)
            speaker.say(text)
        elif choice == "3":
            mark_from_menu(schedule, state, speaker)
        elif choice == "4":
            text = print_stock(schedule)
            print("\n" + text)
            speaker.say(text)
        elif choice == "5":
            text = print_doctor(schedule)
            print("\n" + text)
            speaker.say(text)
        elif choice == "6":
            edit_slots(schedule, speaker)
        elif choice == "7":
            message = "المنبه بيشتغل في الخلفية. سيبه شغال واقفل الشباك عادي."
            print(message)
            speaker.say(message)
            daemon_loop(schedule_path)
        elif choice in ("0", "خ", "q", "exit"):
            speaker.say("مع السلامة.")
            return
        elif "نسخت" in choice or choice.lower() in ("version", "v", "--version"):
            text = version_answer()
            print(text)
            speaker.say(text)
        else:
            print("اختيار غير موجود. اختار من 0 لـ 7، أو اكتب «إيه نسختك».")


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dawa",
        description="دوا — منبه أدوية بيتكلم، لكفيف وشغال بالكيبورد بس.",
    )
    parser.add_argument("--today", action="store_true", help="أدوية النهاردة")
    parser.add_argument("--next", action="store_true", help="الدوا الجاي")
    parser.add_argument("--stock", action="store_true", help="المخزون")
    parser.add_argument("--doctor", action="store_true", help="المكرر والمستني الدكتور")
    parser.add_argument("--daemon", action="store_true", help="شغل المنبه في الخلفية")
    parser.add_argument("--no-dialog", action="store_true", help="بدون نوافذ تنبيه (للاختبار)")
    parser.add_argument("--interval", type=int, default=20, help="كل كام ثانية يفحص (افتراضي 20)")
    parser.add_argument("--taken", metavar="MED_ID", help="سجل إنك أخدت دوا بالاسم")
    parser.add_argument("--speak", metavar="TEXT", help="جرب الصوت")
    parser.add_argument("--check", action="store_true", help="يفحص مرة واحدة ويطلع")
    parser.add_argument("--version", action="version", version="%s %s" % (APP_NAME_EN, VERSION))
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    if IS_WINDOWS:
        try:
            os.system("chcp 65001 >nul")
        except Exception:
            pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.speak:
        Speaker(enabled=True).say(args.speak)
        return 0

    if args.daemon:
        daemon_loop(interval_seconds=max(5, args.interval), dialog=not args.no_dialog)
        return 0

    schedule = load_schedule()
    state = load_state()
    speaker = Speaker(enabled=True)

    if args.today:
        text = print_today(schedule, state)
        print(text)
        speaker.say(text)
        return 0
    if args.next:
        text = print_next(schedule, state)
        print(text)
        speaker.say(text)
        return 0
    if args.stock:
        text = print_stock(schedule)
        print(text)
        speaker.say(text)
        return 0
    if args.doctor:
        text = print_doctor(schedule)
        print(text)
        speaker.say(text)
        return 0
    if args.taken:
        target = args.taken.strip()
        matches = [
            occ
            for occ in occurrences_for_date(schedule, dt.date.today())
            if state["doses"].get(occ.key, {}).get("status") not in ("taken", "skipped")
            and (occ.med_id == target or target in occ.med_name)
        ]
        if not matches:
            print("مفيش دوا بالاسم ده لسه محتاج تسجيل النهاردة.")
            return 1
        mark_dose(schedule, state, matches[0], "taken")
        save_state(state)
        print("تم تسجيل %s." % matches[0].med_name)
        return 0
    if args.check:
        now = dt.datetime.now()
        due = due_occurrences(schedule, state, now)
        for occ in due:
            print(reminder_text(occ, str(schedule.get("patient") or "")))
            remind(schedule, state, occ, speaker, dialog=not args.no_dialog)
        if not due:
            print("مفيش دوا مستحق دلوقتي.")
        return 0

    menu()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
