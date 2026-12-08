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
    """Claude Code keeps warm spare processes (`--bg-spare`) and runs background sessions under
    its daemon (`--bg-pty-host`). Both fire the hooks, but neither is a window you have open."""
    if "--bg-spare" in command:
        return "spare"
    if "--bg-pty-host" in command:
        return "background"
    return "window"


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
        self.kinds: dict = {}                 # pid -> "window" | "background" | "spare"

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
            if s["kind"] == "background":
                continue                      # only sessions you talk to directly go on the panel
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
            s["color"] = self.colors.get(s.get("transcript")) or s.get("auto_color")
            s["title"] = self.colors.title.get(s.get("transcript"))       # from /rename
            out.append(s)
        out.sort(key=lambda s: s.get("started", 0))
        return out


def status_key(sessions: list[dict]) -> tuple:
    full = len(sessions) <= 1
    return tuple((s["id"], s.get("cwd"), s.get("color"), s["view_state"],
                  tuple(s.get("tools", [])) if full else None,
                  int(s.get("turn_secs") or 0) if full else None) for s in sessions)
