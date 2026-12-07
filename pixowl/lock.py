"""Only one pixowl service may own the Bluetooth link at a time."""
from filelock import FileLock, Timeout

from pixowl import paths


def single_instance() -> FileLock | None:
    """Acquire the service lock, or None if another service already holds it."""
    paths.state_dir().mkdir(parents=True, exist_ok=True)
    lk = FileLock(str(paths.lock_path()))
    try:
        lk.acquire(timeout=0)
    except Timeout:
        return None
    return lk
