from __future__ import annotations

import ctypes
import sys

PR_SET_NAME = 15
MAX_NAME_BYTES = 15

def set_process_name(name: str) -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        encoded = name.encode("utf-8")[:MAX_NAME_BYTES]
        return libc.prctl(PR_SET_NAME, encoded, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False
