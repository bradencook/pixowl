"""`pixowl setup`: find a panel over Bluetooth, save it, say hello."""
from __future__ import annotations

import asyncio
import sys
import time

from pixowl import config, servicemgr
from pixowl.client import Client
from pixowl.device import scan


def run_setup(cfg: dict, client: Client) -> int:
    print("Looking for panels (8 s)… close the phone app if it's open.")
    found = asyncio.run(scan(8))
    if not found:
        print("No panels found. Is it plugged in and nearby? Is the phone app closed?", file=sys.stderr)
        return 1
    for i, (addr, name) in enumerate(found, 1):
        print(f"  {i}. {name}  ({addr})")
    pick = 1
    if len(found) > 1:
        raw = input(f"Which one? [1-{len(found)}] ").strip() or "1"
        pick = int(raw)
        if not 1 <= pick <= len(found):
            print("pixowl: no such panel", file=sys.stderr)
            return 1
    addr, name = found[pick - 1]
    if client.reachable():                       # stop first, or it would save its old config over ours
        client.request("POST", "/v1/service/stop")
        for _ in range(30):
            if not client.reachable():
                break
            time.sleep(0.2)
    cfg = config.load_config()
    cfg["device"].update(address=addr, name=name)
    config.save_config(cfg)
    print(f"Saved {name}.")
    servicemgr.start(client)                     # it picks up the new panel
    client.request("POST", "/v1/overlay", {"op": "say", "text": "hello from pixowl", "color": "d97757", "secs": 6})
    print("Your panel should be saying hello. Try: pixowl --help")
    return 0
