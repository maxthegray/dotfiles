#!/usr/bin/env python3
"""Claude Code statusline (tmux): model · cumulative tokens · plan rate limits.

Writes a tmux-formatted status fragment to /tmp/claude_status_$TMUX_PANE, which
~/.tmux.conf cats into status-right. The in-Claude statusline is intentionally
left blank (nothing is printed to stdout) — status lives only in the tmux bar.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

# Last-known rate limits, persisted so the bars can render at session start
# before the first API response populates ctx["rate_limits"].
RATE_CACHE = os.path.expanduser("~/.claude/rate_limits_cache.json")


# "nobold" does nothing visible; it marks the one color that changes with the state.
STATE_COLORS = {"working": "#D7AFFF", "done": "#A7C080", "waiting": "#FF4545", "idle": "#859289"}
FRESH_SECONDS = 60


def tmux(*args):
    return subprocess.run(["tmux", *args], capture_output=True, text=True).stdout.strip()


def publish(pane, state):
    """Tell the window list in ~/.tmux.conf, only on a change: setting an option redraws every pane."""
    value = f"claude-{state}"
    if tmux("display-message", "-p", "-t", pane, "#{@agent_state}").strip() != value:
        tmux("set-option", "-p", "-t", pane, "@agent_state", value)
        subprocess.Popen(
            [os.path.expanduser("~/.local/bin/agent-window"), pane], start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )


def current_state(pane):
    path = f"/tmp/claude_state_{pane}"
    try:
        with open(path) as f:
            state = f.read()
        if state == "done" and time.time() - os.path.getmtime(path) > FRESH_SECONDS:
            # Stay green in a background window until it has been looked at.
            if tmux("display-message", "-p", "-t", pane, "#{&&:#{window_active},#{session_attached}}") == "1":
                state = "idle"
                with open(path, "w") as f:
                    f.write(state)
        return state if state in STATE_COLORS else "idle"
    except OSError:
        return "idle"


def set_state(state):
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return
    try:
        with open(f"/tmp/claude_state_{pane}", "w") as f:
            f.write(state)
        publish(pane, state)
        with open(f"/tmp/claude_status_{pane}") as f:
            status = f.read()
        status = re.sub(r"#\[fg=#\w{6},nobold\]", f"#[fg={STATE_COLORS[state]},nobold]", status)
        with open(f"/tmp/claude_status_{pane}", "w") as f:
            f.write(status)
        tmux("refresh-client", "-S")
    except OSError:
        pass


def clear_if_interrupted(pane, session_id):
    """Esc fires no hook, but Claude Code's session file goes back to idle."""
    path = f"/tmp/claude_state_{pane}"
    try:
        with open(path) as f:
            if f.read() not in ("working", "waiting"):
                return
        since = os.path.getmtime(path)
        for name in glob.glob(os.path.expanduser("~/.claude/sessions/*.json")):
            with open(name) as f:
                session = json.load(f)
            if session.get("sessionId") != session_id:
                continue
            if session.get("status") == "idle" and session.get("statusUpdatedAt", 0) / 1000 > since:
                with open(path, "w") as f:
                    f.write("idle")
            return
    except (OSError, ValueError):
        pass


def load_rate_cache():
    try:
        with open(RATE_CACHE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_rate_cache(limits):
    try:
        with open(RATE_CACHE, "w") as f:
            json.dump(limits, f)
    except OSError:
        pass


def fmt_eta(seconds):
    """Compact time-remaining like 2h12m or 47m."""
    seconds = int(seconds)
    if seconds <= 0:
        return "now"
    h, m = divmod(seconds // 60, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m"


def tmux_bar(pct, w=10):
    filled = int(round(pct * w))
    if pct < 0.6:
        fill = "#[fg=#A7C080]"   # green
    elif pct < 0.85:
        fill = "#[fg=#DBBC7F]"   # amber — getting full
    else:
        fill = "#[fg=#E67E80]"   # red — compaction near
    track = "#[fg=#3d3d3d]"
    tail = "#[fg=#859289]"
    return f"{fill}{'━' * filled}{track}{'╌' * (w - filled)}{tail}"


def main():
    try:
        ctx = json.load(sys.stdin)
    except Exception:
        ctx = {}
    model = ctx.get("model") or {}
    model_name = model.get("display_name") or model.get("id") or ""
    effort = (ctx.get("effort") or {}).get("level") or ""

    # Plan rate limits (Pro/Max only, present after the first API response).
    # Cache live values; fall back to the cache at session start so the bars
    # render before the first response. Stale values are tagged with "~".
    limits = ctx.get("rate_limits") or {}
    if limits.get("five_hour") or limits.get("seven_day"):
        save_rate_cache(limits)
        stale = False
    else:
        limits = load_rate_cache()
        stale = True

    tmux_pane = os.environ.get("TMUX_PANE")
    if tmux_pane:
        clear_if_interrupted(tmux_pane, ctx.get("session_id"))
        try:
            state = current_state(tmux_pane)
            publish(tmux_pane, state)
            tmux_parts = []
            if model_name:
                if effort:
                    seg = f"#[fg=#83a598]{model_name} #[fg={STATE_COLORS[state]},nobold]{effort}"
                else:
                    seg = f"#[fg={'#83a598' if state == 'idle' else STATE_COLORS[state]},nobold]{model_name}"
                tmux_parts.append(seg + "#[fg=#859289]")
            now = time.time()
            for label, key, width, show_reset in (
                ("5h", "five_hour", 10, True),
                ("7d", "seven_day", 4, False),
            ):
                window = limits.get(key) or {}
                used = window.get("used_percentage")
                if used is None:
                    continue
                resets_at = window.get("resets_at")
                if stale and resets_at and now >= resets_at:
                    used = 0  # window rolled over since the cache was written
                tag = "~" if stale else ""
                seg = f"{tag}{label} {tmux_bar(min(used / 100.0, 1.0), width)} {used:.0f}%"
                if show_reset and resets_at and resets_at - now > 0:
                    seg += f" #[fg=#859289]{fmt_eta(resets_at - now)}"
                tmux_parts.append(seg)
            sep = " #[fg=#3d3d3d]│#[fg=#859289] "
            tmux_status = "#[fg=#3d3d3d]│#[fg=#859289] " + sep.join(tmux_parts) + " "
            with open(f"/tmp/claude_status_{tmux_pane}", "w") as f:
                f.write(tmux_status)
        except OSError:
            pass


if __name__ == "__main__":
    if len(sys.argv) > 1:
        set_state(sys.argv[1])
    else:
        main()
