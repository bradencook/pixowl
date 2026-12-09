"""Read the session files the hook writes, and follow `/color` from the transcripts."""
import json
import os
import subprocess
import time
from pathlib import Path

DONE_BURST_SECS = 2.2


def pid_alive(pid) -> bool:
    if not pid:
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def proc_command(pid) -> str:
    """The process's full command line ("" if unknown)."""
    if not pid:
        return ""
    try:
        return subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                              text=True, timeout=2).stdout.strip()
    except Exception:
        return ""


def kind_of(command: str) -> str:
    """Claude Code keeps warm spare processes (`--bg-spare`) that fire SessionStart before anyone
    uses them. Daemon-hosted (`--bg-pty-host`) sessions run in Claude Code's background daemon:
    the conversation you're talking to can be moved into one (your window then shows it), and it
    keeps running there after you close that window."""
    if "--bg-spare" in command:
        return "spare"
    return "daemon" if "--bg-pty-host" in command else "session"


def continued_in(transcript) -> str | None:
    """Claude Code can move a conversation to a new session; the old transcript then ends with
    {"type": "continued-in", "continuedInSessionId": X}. Returns X."""
    try:
        with open(transcript, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4096))
            tail = f.read().decode("utf-8", "ignore").strip().splitlines()
        rec = json.loads(tail[-1]) if tail else {}
        return rec.get("continuedInSessionId") if rec.get("type") == "continued-in" else None
    except Exception:
        return None


HIDDEN = "hidden.json"


def hidden(addon_dir: Path) -> dict:
    try:
        return json.loads((Path(addon_dir) / HIDDEN).read_text())
    except Exception:
        return {}


def hide(addon_dir: Path, sid: str, now: float | None = None) -> None:
    """Keep a session off the panel until it does something new (or needs you)."""
    h = hidden(addon_dir)
    h[sid] = time.time() if now is None else now
    path = Path(addon_dir) / HIDDEN
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(h))
    tmp.replace(path)


class TranscriptWatcher:
    """Claude Code appends {"type":"agent-color","agentColor":X} to the transcript when the user
    runs /color, and {"type":"custom-title","customTitle":X} on /rename. Transcripts get big, so
    read them incrementally."""

    def __init__(self):
        self.pos: dict = {}
        self.color: dict = {}
        self.title: dict = {}

    def _read(self, path) -> None:
        if not path:
            return None
        try:
            size = os.path.getsize(path)
            start = self.pos.get(path, 0)
            if size < start:
                start = 0
            if size > start:
                with open(path, "rb") as f:
                    f.seek(start)
                    chunk = f.read()
                cut = chunk.rfind(b"\n") + 1
                for line in chunk[:cut].splitlines():
                    if b'"agent-color"' in line or b'"custom-title"' in line:
                        try:
                            rec = json.loads(line)
                        except Exception:
                            continue
                        if rec.get("type") == "agent-color":
                            self.color[path] = rec.get("agentColor")
                        elif rec.get("type") == "custom-title":
                            self.title[path] = rec.get("customTitle") or None
                self.pos[path] = start + cut
        except OSError:
            pass

    def get(self, path):
        """The session's /color, or None."""
        if not path:
            return None
        self._read(path)
        c = self.color.get(path)
        return None if c in (None, "default") else c


def was_interrupted(transcript) -> bool:
    """Esc mid-turn fires no Stop hook, but the transcript's last line says so."""
    try:
        with open(transcript, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4096))
            tail = f.read().decode("utf-8", "ignore").strip().splitlines()
        return bool(tail) and "interrupted by user" in tail[-1].lower()
    except Exception:
        return False


class Sessions:
    def __init__(self, sess_dir: Path):
        self.dir = sess_dir
        self.colors = TranscriptWatcher()
        self.done_seen: dict = {}
        self.interrupts: dict = {}
        self.kinds: dict = {}                 # pid -> "session" | "spare"
        self.moved: dict = {}                 # (transcript, size) -> session it continued in

    def load(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        out = []
        hide_at = hidden(self.dir.parent)
        for p in self.dir.glob("*.json"):
            try:
                s = json.loads(p.read_text())
            except Exception:
                continue
            if not pid_alive(s.get("pid")) or now - s.get("updated", now) > 12 * 3600:
                for q in (p, Path(f"{p}.lock")):
                    q.unlink(missing_ok=True)
                continue
            pid = s.get("pid")
            if pid not in self.kinds:
                self.kinds[pid] = kind_of(proc_command(pid))
            s["kind"] = self.kinds[pid]
            if s["kind"] == "spare" and not s.get("turn_start"):
                continue                      # handed out as a session once someone types in it
            if s["id"] in hide_at and s.get("since", 0) <= hide_at[s["id"]] and s.get("state") != "attention":
                continue
            st = s.get("state", "idle")
            if st == "done":
                seen = self.done_seen.setdefault((s["id"], s.get("since")), now)
                if now - s.get("since", now) > 20 or now - seen > DONE_BURST_SECS:
                    st = "ready"
            if st == "thinking" and s.get("transcript"):
                key = (s["id"], s.get("updated"))
                if key not in self.interrupts or now - self.interrupts[key][1] > 2:
                    self.interrupts[key] = (was_interrupted(s["transcript"]), now)
                if self.interrupts[key][0]:
                    st = "ready"
            s["view_state"] = st
            s["color"] = self.colors.get(s.get("transcript"))              # from /color
            s["title"] = self.colors.title.get(s.get("transcript"))       # from /rename
            s["moved_to"] = self._moved_to(s.get("transcript"))
            out.append(s)
        # A conversation that moved to a new session: drop the old copy (it would stay "working"
        # forever) and let the new one keep its colour and name. A daemon session shows only
        # while the window it moved from is open: that window is how you're talking to it.
        by_id = {s["id"]: s for s in out}
        watched = set()
        for s in out:
            new = by_id.get(s["moved_to"])
            if new is not None:
                watched.add(new["id"])
                new["color"] = new["color"] or s["color"] or s.get("auto_color")
                new["title"] = new["title"] or s["title"]
        out = [s for s in out if s["moved_to"] is None
               and (s["kind"] != "daemon" or s["id"] in watched)]
        for s in out:
            s["color"] = s["color"] or s.get("auto_color")
        out.sort(key=lambda s: s.get("started", 0))
        return out

    def _moved_to(self, transcript):
        if not transcript:
            return None
        try:
            key = (transcript, os.path.getsize(transcript))
        except OSError:
            return None
        if key not in self.moved:
            self.moved[key] = continued_in(transcript)
        return self.moved[key]


def status_key(sessions: list[dict]) -> tuple:
    """What the screen depends on. Each new GIF restarts the panel's animation, so nothing that
    changes mid-turn (like the tool trail) may be in it while a session is working."""
    full = len(sessions) <= 1
    return tuple((s["id"], s.get("cwd"), s.get("color"), s["view_state"],
                  tuple(s.get("tools", [])) if full and s["view_state"] != "thinking" else None,
                  int(s.get("turn_secs") or 0) if full else None) for s in sessions)
