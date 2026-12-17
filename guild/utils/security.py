from __future__ import annotations

SECURE = "secure"
INSECURE = "insecure"
ERROR = "error"
NEUTRAL = "neutral"

def security_state(scheme: str, certificate_rejected: bool = False, load_failed: bool = False) -> str:
    if certificate_rejected:
        return ERROR
    if load_failed:
        return NEUTRAL
    scheme = (scheme or "").lower()
    if scheme == "https":
        return SECURE
    if scheme == "http":
        return INSECURE
    return NEUTRAL
