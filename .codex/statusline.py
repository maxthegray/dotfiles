#!/usr/bin/env python3
"""Codex tmux status: model/effort and the real plan rate-limit windows."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time

STATE_DB = os.path.expanduser("~/.codex/state_5.sqlite")
RATE_CACHE = os.path.expanduser("~/.codex/rate_limits_cache.json")
MODEL_CACHE = os.path.expanduser("~/.codex/model_cache.json")

# "nobold" does nothing visible; it marks the one color that changes with the state.
STATE_COLORS = {"working": "#8192FE", "done": "#A7C080", "waiting": "#FF4545", "idle": "#859289"}
EVENT_STATES = {
    "SessionStart": "idle",
    "UserPromptSubmit": "working",
    "PostToolUse": "working",
    "PermissionRequest": "waiting",
    "Stop": "done",
    "Interrupt": "idle",
}


def load_json(path):
    try:
        with open(path) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_json(path, value):
    try:
        with open(path, "w") as handle:
            json.dump(value, handle)
    except OSError:
        pass


def thread_info(session_id):
    if not session_id:
        return {}
    try:
        con = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        row = con.execute(
            "SELECT rollout_path, model, reasoning_effort FROM threads WHERE id = ?",
            (session_id,),
        ).fetchone()
        con.close()
        return dict(row) if row else {}
    except (OSError, sqlite3.Error):
        return {}


def latest_event(path, kind):
    """Read the newest event of one kind without loading a large rollout in memory."""
    if not path:
        return {}
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            end = handle.tell()
            block = b""
            while end > 0:
                size = min(65536, end)
                end -= size
                handle.seek(end)
                block = handle.read(size) + block
                lines = block.splitlines()
                if end > 0 and lines:
                    block = lines.pop(0)
                else:
                    block = b""
                for raw in reversed(lines):
                    if f'"type":"{kind}"'.encode() not in raw:
                        continue
                    event = json.loads(raw)
                    payload = event.get("payload") or {}
                    if kind in (event.get("type"), payload.get("type")):
                        return payload
    except (OSError, ValueError):
        pass
    return {}


def tmux(*args):
    binary = shutil.which("tmux") or "/opt/homebrew/bin/tmux"
    try:
        return subprocess.run([binary, *args], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def find_pane(session_id, cwd, typing):
    """Hooks run in the shared app-server daemon, whose TMUX_PANE is wherever it was started.

    A prompt comes from the pane being typed in, so that ties the session to its pane;
    until then, match on the folder.
    """
    fields = ("pane_id", "pane_current_command", "pane_current_path", "@codex_session",
              "#{&&:#{pane_active},#{&&:#{window_active},#{session_attached}}}")
    fmt = "\t".join(f if f.startswith("#") else f"#{{{f}}}" for f in fields)
    panes = [line.split("\t") for line in tmux("list-panes", "-a", "-F", fmt).splitlines()]
    panes = [p for p in panes if len(p) == len(fields) and p[1] == "codex"]
    here = [p for p in panes if cwd and os.path.realpath(p[2]) == os.path.realpath(cwd)]
    known = [p for p in panes if session_id and p[3] == session_id]
    typed = [p for p in here if typing and p[4] == "1"]
    unclaimed = [p for p in here if not p[3]]
    match = typed or known or unclaimed or here
    if not match:
        return None
    pane = match[0][0]
    if session_id and typing:
        for p in known:
            if p[0] != pane:
                tmux("set-option", "-pu", "-t", p[0], "@codex_session")
                reset(p[0])
        tmux("set-option", "-p", "-t", pane, "@codex_session", session_id)
    return pane


def read_state(pane):
    try:
        with open(f"/tmp/codex_state_{pane}") as handle:
            state = handle.read()
        return state if state in STATE_COLORS else "idle"
    except OSError:
        return "idle"


def publish(pane, state):
    """Tell the window list in ~/.tmux.conf, only on a change: setting an option redraws every pane."""
    value = f"codex-{state}"
    if tmux("display-message", "-p", "-t", pane, "#{@agent_state}").strip() != value:
        tmux("set-option", "-p", "-t", pane, "@agent_state", value)
        subprocess.Popen(
            [os.path.expanduser("~/.local/bin/agent-window"), pane], start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )


def write_state(pane, state):
    try:
        with open(f"/tmp/codex_state_{pane}", "w") as handle:
            handle.write(state)
    except OSError:
        pass
    publish(pane, state)


def reset(pane):
    """Back to blue: a finished answer has been seen (~/.local/bin/tmux-codex), or the session moved."""
    write_state(pane, "idle")
    path = f"/tmp/codex_status_{pane}"
    try:
        with open(path) as handle:
            status = handle.read()
        seen = os.stat(path)
        with open(path, "w") as handle:
            handle.write(re.sub(r"#\[fg=#\w{6},nobold\]", f"#[fg={STATE_COLORS['idle']},nobold]", status))
        os.utime(path, (seen.st_atime, seen.st_mtime))
    except OSError:
        pass


def fmt_eta(seconds):
    seconds = int(seconds)
    if seconds <= 0:
        return "now"
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours}h{minutes:02d}m" if hours else f"{minutes}m"


def tmux_bar(pct, width):
    pct = max(0.0, min(float(pct), 1.0))
    filled = int(round(pct * width))
    if pct < 0.60:
        colour = "#[fg=#A7C080]"
    elif pct < 0.85:
        colour = "#[fg=#DBBC7F]"
    else:
        colour = "#[fg=#E67E80]"
    return f"{colour}{'━' * filled}#[fg=#3d3d3d]{'╌' * (width - filled)}#[fg=#859289]"


def window_label(window):
    minutes = window.get("window_minutes")
    if minutes == 300:
        return "5h"
    if minutes == 10080:
        return "7d"
    if isinstance(minutes, (int, float)):
        return f"{minutes / 1440:g}d" if minutes >= 1440 else f"{minutes / 60:g}h"
    return "limit"


def main():
    try:
        ctx = json.load(sys.stdin)
    except Exception:
        ctx = {}

    session_id = ctx.get("session_id") or ctx.get("thread_id") or ""
    thread = thread_info(session_id)
    transcript = ctx.get("transcript_path") or thread.get("rollout_path")
    usage = latest_event(transcript, "token_count")
    limits = usage.get("rate_limits") or {}
    stale = not bool(limits.get("primary") or limits.get("secondary"))
    if stale:
        limits = load_json(RATE_CACHE)
    else:
        save_json(RATE_CACHE, limits)

    model = ctx.get("model") or thread.get("model") or ""
    effort = ctx.get("reasoning_effort") or ctx.get("effort") or thread.get("reasoning_effort") or ""
    if isinstance(effort, dict):
        effort = effort.get("level") or ""

    # Some hook events omit model/effort; reuse the last value seen for this pane
    # so the model name never flickers out between turns or during tool use.
    pane = os.environ.get("TMUX_PANE")
    event = ctx.get("hook_event_name")
    if event:
        pane = find_pane(session_id, ctx.get("cwd"), event == "UserPromptSubmit")
        state = EVENT_STATES.get(event)
        # With auto_review, Codex settles the request itself and never asks.
        if state == "waiting" and latest_event(transcript, "turn_context").get("approvals_reviewer") == "auto_review":
            state = "working"
        if pane and state:
            write_state(pane, state)
    model_cache = load_json(MODEL_CACHE)
    if model:
        if pane:
            model_cache[pane] = {"model": model, "effort": effort}
            save_json(MODEL_CACHE, model_cache)
    elif pane:
        remembered = model_cache.get(pane) or {}
        model = remembered.get("model", "")
        effort = effort or remembered.get("effort", "")

    if not pane:
        return
    parts = []
    if model:
        state = read_state(pane)
        if effort:
            model_part = f"#[fg=#83a598]{model} #[fg={STATE_COLORS[state]},nobold]{effort}"
        else:
            model_part = f"#[fg={'#83a598' if state == 'idle' else STATE_COLORS[state]},nobold]{model}"
        parts.append(model_part + "#[fg=#859289]")

    now = time.time()
    for key, width, show_reset in (("primary", 10, True), ("secondary", 4, False)):
        window = limits.get(key) or {}
        used = window.get("used_percent")
        if used is None:
            continue
        resets_at = window.get("resets_at")
        if stale and resets_at and now >= resets_at:
            used = 0
        segment = f"{'~' if stale else ''}{window_label(window)} {tmux_bar(used / 100, width)} {used:.0f}%"
        if show_reset and resets_at and resets_at > now:
            segment += f" #[fg=#859289]{fmt_eta(resets_at - now)}"
        parts.append(segment)

    if not parts:
        return
    separator = " #[fg=#3d3d3d]│#[fg=#859289] "
    status = "#[fg=#3d3d3d]│#[fg=#859289] " + separator.join(parts) + " "
    try:
        with open(f"/tmp/codex_status_{pane}", "w") as handle:
            handle.write(status)
    except OSError:
        pass
    tmux("refresh-client", "-S")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        reset(sys.argv[1])
    else:
        main()
