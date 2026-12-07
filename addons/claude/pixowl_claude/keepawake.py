"""macOS: while a session is working (and 2 min after), hold `caffeinate -s` so the Mac doesn't
idle-sleep on AC power (the display may still sleep). Tied to the service's pid."""
import os
import shutil
import subprocess

GRACE_SECS = 120


class KeepAwake:
    def __init__(self):
        self.proc = None
        self.last_busy = 0.0

    def update(self, working: bool, now: float, enabled: bool = True) -> bool:
        if working:
            self.last_busy = now
        want = enabled and shutil.which("caffeinate") is not None and now - self.last_busy < GRACE_SECS
        running = self.proc is not None and self.proc.poll() is None
        if want and not running:
            self.proc = subprocess.Popen(["caffeinate", "-s", "-w", str(os.getpid())])
        elif not want and running:
            self.stop()
        return want

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = None
