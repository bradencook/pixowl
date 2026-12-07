"""The repo is public: no personal data, machine paths or real device addresses."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# split so this file doesn't match itself
BANNED = [re.compile(p) for p in ("/Us" + "ers/", "braden" + "c@", "69FF" + "E702")]
UUID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")
ZERO = "00000000-0000-0000-0000-000000000000"


def tracked_files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / f for f in out.splitlines() if (ROOT / f).is_file()]


def test_no_personal_data_in_repo():
    leaks = []
    for f in tracked_files():
        try:
            text = f.read_text()
        except UnicodeDecodeError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if any(p.search(line) for p in BANNED) or any(u != ZERO for u in UUID.findall(line)):
                leaks.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:100]}")
    assert not leaks, "personal data in tracked files:\n" + "\n".join(leaks)
