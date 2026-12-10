"""Claude Code hook → per-session state file. Must be fast (stdlib + pixowl.paths only) and must
never fail the hook. Wired to SessionStart, UserPromptSubmit, PreToolUse, PostToolUse,
PermissionRequest, Notification, Stop, StopFailure, SessionEnd by `pixowl claude install`."""
import fcntl
import json
import os
import socket
import subprocess
import sys
import time

from pixowl import paths

PALETTE = ["cyan", "purple", "yellow", "pink", "blue", "orange", "green", "red"]
SWATCH = {"cyan": "🩵", "purple": "🟣", "yellow": "🟡", "pink": "🩷", "blue": "🔵",
          "orange": "🟠", "green": "🟢", "red": "🔴"}


def addon_dir():
    return paths.state_dir() / "claude"


def sess_dir():
    return addon_dir() / "sessions"


def _write(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def find_claude_pid():
    pid = os.getppid()
    for _ in range(6):
        out = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        if not out:
            break
        ppid, comm = out.split(None, 1)
        if "claude" in os.path.basename(comm).lower():
            return pid
        pid = int(ppid)
    return None


def pick_color(sid):
    """First /color name not used by another open session (auto or chosen with /color)."""
    used = set()
    for name in os.listdir(sess_dir()):
        if name.endswith(".json") and not name.startswith(sid):
            try:
                with open(sess_dir() / name) as f:
                    o = json.load(f)
                used.add(o.get("auto_color"))
            except Exception:
                pass
    try:
        with open(addon_dir() / "colors.json") as f:          # effective colours, kept by the add-on
            used |= {c for k, c in json.load(f).items() if k != sid}
    except Exception:
        pass
    free = [c for c in PALETTE if c not in used]
    return (free or PALETTE)[0]


def chosen_color(transcript):
    """The last /color the transcript records (a resumed session keeps it), or None."""
    color = None
    try:
        with open(transcript, "rb") as f:
            for line in f:
                if b'"agent-color"' in line:
                    try:
                        color = json.loads(line).get("agentColor")
                    except ValueError:
                        pass
    except (OSError, TypeError):
        return None
    return color if color in SWATCH else None


def handle(ev, now=None):
    """Update the session file for one hook event. Returns a colour hint to show, if any."""
    now = time.time() if now is None else now
    name, sid = ev.get("hook_event_name"), ev.get("session_id")
    if not sid or (addon_dir() / "disabled").exists():
        return None
    sess_dir().mkdir(parents=True, exist_ok=True)
    path = sess_dir() / f"{sid}.json"
    if name == "SessionEnd":
        for p in (path, f"{path}.lock"):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
        return None
    with open(f"{path}.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            with open(path) as f:
                st = json.load(f)
        except Exception:
            st = {"id": sid, "started": now, "state": "idle", "since": now, "tools": []}
        st["cwd"] = ev.get("cwd") or st.get("cwd", "")
        st["transcript"] = ev.get("transcript_path") or st.get("transcript")
        if not st.get("pid"):
            st["pid"] = find_claude_pid()
        hint = None
        if not st.get("auto_color"):
            st["auto_color"] = chosen_color(st["transcript"])
            if not st["auto_color"]:
                st["auto_color"] = hint = pick_color(sid)
        prev = st.get("state")
        new = prev
        if name == "SessionStart":
            new = "idle" if prev not in ("thinking", "attention") else prev
        elif name == "UserPromptSubmit":
            new = "thinking"
            st.update(turn_start=now, tools=[])
            st.pop("turn_secs", None)
        elif name == "PreToolUse":
            new = "thinking"
            st["tools"] = (st.get("tools", []) + [ev.get("tool_name", "?")])[-64:]
        elif name == "PostToolUse":
            if prev == "attention":
                new = "thinking"
        elif name == "PermissionRequest":
            new = "attention"
        elif name == "Notification":
            nt = ev.get("notification_type", "")
            if nt in ("permission_prompt", "elicitation_dialog") or (not nt and prev == "thinking"):
                new = "attention"
        elif name == "Stop":
            new = "done"
            if st.get("turn_start"):
                st["turn_secs"] = now - st["turn_start"]
        elif name == "StopFailure":
            new = "error"
        if new != prev:
            st["state"], st["since"] = new, now
        st["updated"] = now
        _write(path, st)
    return hint if name in ("SessionStart", "UserPromptSubmit") else None


def _port():
    try:
        import tomllib
        with open(paths.config_path(), "rb") as f:
            return int(tomllib.load(f).get("api", {}).get("port", 7695))
    except Exception:
        return 7695


def spawn_service_if_needed():
    """Start the pixowl service in the background if nothing listens (spawn-on-demand)."""
    try:
        with socket.create_connection(("127.0.0.1", _port()), timeout=0.15):
            return
    except OSError:
        pass
    subprocess.Popen([sys.executable, "-m", "pixowl", "service", "run"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    try:
        hint = handle(json.load(sys.stdin))
        if not os.environ.get("PIXOWL_HOOK_NO_SPAWN"):
            spawn_service_if_needed()
        if hint:
            print(json.dumps({"systemMessage": f"{SWATCH[hint]} LED tile: {hint}  ·  run /color {hint} to match"}))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
