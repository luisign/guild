from __future__ import annotations
from html import escape
from guild import i18n
from guild.i18n import tr
from guild.ui import theme

_NETWORK_KEYS = {
    "ERR_NAME_NOT_RESOLVED": "error.name_not_resolved",
    "ERR_CONNECTION_REFUSED": "error.connection_refused",
    "ERR_CONNECTION_RESET": "error.connection_closed",
    "ERR_CONNECTION_CLOSED": "error.connection_closed",
    "ERR_CONNECTION_TIMED_OUT": "error.timed_out",
    "ERR_TIMED_OUT": "error.timed_out",
    "ERR_INTERNET_DISCONNECTED": "error.internet_disconnected",
    "ERR_NETWORK_CHANGED": "error.network_changed",
}
_GENERIC_NETWORK_KEY = "error.generic"

_CERTIFICATE_KEYS = {
    "ERR_CERT_AUTHORITY_INVALID": "error.cert.authority_invalid",
    "ERR_CERT_DATE_INVALID": "error.cert.date_invalid",
    "ERR_CERT_COMMON_NAME_INVALID": "error.cert.common_name_invalid",
    "ERR_CERT_REVOKED": "error.cert.revoked",
    "ERR_CERT_WEAK_SIGNATURE_ALGORITHM": "error.cert.weak_signature",
}
_GENERIC_CERTIFICATE_KEY = "error.cert.generic"

def _code(error_string: str) -> str:
    return (error_string or "").strip().split("::")[-1]

def network_error_message(error_string: str) -> tuple[str, str]:
    prefix = _NETWORK_KEYS.get(_code(error_string), _GENERIC_NETWORK_KEY)
    return tr(f"{prefix}.title"), tr(f"{prefix}.text")

def certificate_error_message(error_string: str) -> str:
    return tr(_CERTIFICATE_KEYS.get(_code(error_string), _GENERIC_CERTIFICATE_KEY))

_STYLE = """
html{{background:linear-gradient({top},{bottom});min-height:100%}}
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
     font-family:system-ui,-apple-system,"Segoe UI",sans-serif;color:{text}}}
main{{max-width:34rem;padding:2rem 2.25rem;background:{surface};border:1px solid {border};border-radius:16px;
     box-shadow:0 8px 32px {shadow};margin:1.5rem}}
h1{{font-size:1.4rem;margin:0 0 .75rem}}
p{{line-height:1.55;margin:.5rem 0}}
.url{{word-break:break-all;color:{secondary};font-size:.95rem}}
.hint{{color:{secondary};font-size:.95rem}}
.code{{margin-top:1.25rem;font-size:.8rem;color:{secondary};font-family:ui-monospace,monospace}}
.cert h1{{color:{error}}}
"""

def _style() -> str:
    p = theme.PALETTE
    red, green, blue = theme.SHADOW_RGB
    alpha = 0.08 if not theme.is_dark() else 0.45
    return _STYLE.format(
        top=p["gradient_top"],
        bottom=p["gradient_bottom"],
        text=p["text"],
        surface=p["surface"],
        border=p["border"],
        shadow=f"rgba({red},{green},{blue},{alpha})",
        secondary=p["text_secondary"],
        error=p["error"],
    )

def _page(title: str, body: str, css_class: str = "") -> str:
    return (
        f'<!doctype html><html lang="{i18n.current()}"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title><style>{_style()}</style></head>"
        f'<body class="{css_class}"><main>{body}</main></body></html>'
    )

def render_certificate_error(url: str, error_string: str) -> str:
    body = (
        f"<h1>{escape(tr('error.cert.title'))}</h1>"
        f'<p class="url">{escape(url)}</p>'
        f"<p>{escape(certificate_error_message(error_string))}</p>"
        f'<p class="hint">{escape(tr("error.cert.hint"))}</p>'
        f'<p class="code">{escape(tr("error.code", code=error_string))}</p>'
    )
    return _page(tr("error.cert.title"), body, "cert")

def render_network_error(url: str, error_string: str) -> str:
    title, text = network_error_message(error_string)
    body = (
        f"<h1>{escape(title)}</h1>"
        f'<p class="url">{escape(url)}</p>'
        f"<p>{escape(text)}</p>"
        f'<p class="hint">{escape(tr("error.retry"))}</p>'
        f'<p class="code">{escape(tr("error.code", code=error_string))}</p>'
    )
    return _page(title, body)
