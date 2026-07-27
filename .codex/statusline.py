#!/usr/bin/env python3
"""Codex tmux status: model/effort and the real plan rate-limit windows."""

import json
import os
import sqlite3
import sys
import time

STATE_DB = os.path.expanduser("~/.codex/state_5.sqlite")
RATE_CACHE = os.path.expanduser("~/.codex/rate_limits_cache.json")
MODEL_CACHE = os.path.expanduser("~/.codex/model_cache.json")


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


def latest_usage(path):
    """Read the newest token_count event without loading a large rollout in memory."""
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
                    if b'"type":"token_count"' not in raw:
                        continue
                    event = json.loads(raw)
                    payload = event.get("payload") or {}
                    if payload.get("type") == "token_count":
                        return payload
    except (OSError, ValueError):
        pass
    return {}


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
    usage = latest_usage(ctx.get("transcript_path") or thread.get("rollout_path"))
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
    model_cache = load_json(MODEL_CACHE)
    if model:
        if pane:
            model_cache[pane] = {"model": model, "effort": effort}
            save_json(MODEL_CACHE, model_cache)
    elif pane:
        remembered = model_cache.get(pane) or {}
        model = remembered.get("model", "")
        effort = effort or remembered.get("effort", "")

    parts = []
    if model:
        model_part = f"#[fg=#83a598]{model}"
        if effort:
            model_part += f" #[fg=#859289]{effort}"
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
            segment += f" #[fg=#859289]({fmt_eta(resets_at - now)})"
        parts.append(segment)

    if not pane or not parts:
        return
    separator = " #[fg=#3d3d3d]│#[fg=#859289] "
    status = "#[fg=#3d3d3d]│#[fg=#859289] " + separator.join(parts) + " "
    try:
        with open(f"/tmp/codex_status_{pane}", "w") as handle:
            handle.write(status)
    except OSError:
        pass


if __name__ == "__main__":
    main()
