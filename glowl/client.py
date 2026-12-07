"""Tiny stdlib HTTP client for the glowl service (used by the CLI and hooks: fast to import)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request


BUSY = "the glowl service is busy (still working on an earlier command); check `glowl status`"


class GlowlError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, base_url: str = "http://127.0.0.1:7695", token: str = ""):
        self.base_url, self.token = base_url.rstrip("/"), token

    def request(self, method: str, path: str, body: dict | None = None, timeout: float = 20) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error", e.reason)
            except Exception:
                msg = str(e.reason)
            raise GlowlError(msg, e.code) from e
        except TimeoutError as e:            # connected, but no answer in time: busy, not missing
            raise GlowlError(BUSY, -1) from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, TimeoutError):
                raise GlowlError(BUSY, -1) from e
            raise GlowlError("glowl service is not running", 0) from e
        except ConnectionError as e:
            raise GlowlError("glowl service is not running", 0) from e

    def reachable(self) -> bool:
        try:
            self.request("GET", "/v1/status", timeout=2)
            return True
        except GlowlError as e:
            return e.status != 0

    def ensure_service(self, timeout: float = 5) -> None:
        """Start the service in the background if nothing answers (spawn-on-demand)."""
        if self.reachable():
            return
        kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": 0x00000008}
        subprocess.Popen([sys.executable, "-m", "glowl", "service", "run"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.reachable():
                return
            time.sleep(0.2)
        raise GlowlError("couldn't start the glowl service — see `glowl service logs`")
