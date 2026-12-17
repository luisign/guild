from __future__ import annotations

from html import escape

_NETWORK_MESSAGES = {
    "ERR_NAME_NOT_RESOLVED": (
        "Não foi possível encontrar o site",
        "O endereço não foi reconhecido. Confira se foi digitado corretamente e se há conexão com a internet.",
    ),
    "ERR_CONNECTION_REFUSED": (
        "O site recusou a conexão",
        "O servidor está fora do ar ou não aceita conexões neste endereço e nesta porta.",
    ),
    "ERR_CONNECTION_RESET": (
        "A conexão foi interrompida",
        "A conexão foi encerrada antes de a página carregar. Tente novamente em instantes.",
    ),
    "ERR_CONNECTION_CLOSED": (
        "A conexão foi interrompida",
        "A conexão foi encerrada antes de a página carregar. Tente novamente em instantes.",
    ),
    "ERR_CONNECTION_TIMED_OUT": (
        "O site demorou demais para responder",
        "O servidor não respondeu a tempo. Tente novamente em instantes.",
    ),
    "ERR_TIMED_OUT": (
        "O site demorou demais para responder",
        "O servidor não respondeu a tempo. Tente novamente em instantes.",
    ),
    "ERR_INTERNET_DISCONNECTED": (
        "Sem conexão com a internet",
        "Verifique a rede e tente novamente.",
    ),
    "ERR_NETWORK_CHANGED": (
        "A conexão mudou durante o carregamento",
        "A rede foi alterada enquanto a página carregava. Tente novamente.",
    ),
}
_GENERIC_NETWORK = (
    "Não foi possível carregar a página",
    "Ocorreu um problema ao acessar este endereço. Tente novamente em instantes.",
)

_CERTIFICATE_MESSAGES = {
    "ERR_CERT_AUTHORITY_INVALID": "O certificado do site não foi emitido por uma autoridade confiável.",
    "ERR_CERT_DATE_INVALID": "O certificado do site expirou ou ainda não é válido.",
    "ERR_CERT_COMMON_NAME_INVALID": "O certificado do site foi emitido para outro endereço.",
    "ERR_CERT_REVOKED": "O certificado do site foi revogado pela autoridade que o emitiu.",
    "ERR_CERT_WEAK_SIGNATURE_ALGORITHM": "O certificado do site usa uma assinatura considerada fraca.",
}
_GENERIC_CERTIFICATE = "O certificado do site não pôde ser validado."

CERTIFICATE_TITLE = "Conexão não segura"
CERTIFICATE_HINT = (
    "Por segurança, o Guild não carrega esta página. Suas informações não foram enviadas. "
    "Se o problema persistir, o site pode estar mal configurado ou a rede pode estar interceptando a conexão."
)

def _code(error_string: str) -> str:
    """Extrai o código curto (``ERR_...``) de textos como ``net::ERR_CONNECTION_REFUSED``."""
    return (error_string or "").strip().split("::")[-1]

def network_error_message(error_string: str) -> tuple[str, str]:
    return _NETWORK_MESSAGES.get(_code(error_string), _GENERIC_NETWORK)

def certificate_error_message(error_string: str) -> str:
    return _CERTIFICATE_MESSAGES.get(_code(error_string), _GENERIC_CERTIFICATE)

_STYLE = """
html{background:#f4f6fb}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
     font-family:system-ui,-apple-system,"Segoe UI",sans-serif;color:#1c2333}
main{max-width:34rem;padding:2rem 2.25rem;background:#fff;border-radius:16px;
     box-shadow:0 8px 32px rgba(28,35,51,.10);margin:1.5rem}
h1{font-size:1.4rem;margin:0 0 .75rem}
p{line-height:1.55;margin:.5rem 0}
.url{word-break:break-all;color:#4a5568;font-size:.95rem}
.hint{color:#4a5568;font-size:.95rem}
.code{margin-top:1.25rem;font-size:.8rem;color:#718096;font-family:ui-monospace,monospace}
.cert h1{color:#b3261e}
"""

def _page(title: str, body: str, css_class: str = "") -> str:
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title><style>{_STYLE}</style></head>"
        f'<body class="{css_class}"><main>{body}</main></body></html>'
    )

def render_certificate_error(url: str, error_string: str) -> str:
    body = (
        f"<h1>{escape(CERTIFICATE_TITLE)}</h1>"
        f'<p class="url">{escape(url)}</p>'
        f"<p>{escape(certificate_error_message(error_string))}</p>"
        f'<p class="hint">{escape(CERTIFICATE_HINT)}</p>'
        f'<p class="code">Código: {escape(error_string)}</p>'
    )
    return _page(CERTIFICATE_TITLE, body, "cert")

def render_network_error(url: str, error_string: str) -> str:
    title, text = network_error_message(error_string)
    body = (
        f"<h1>{escape(title)}</h1>"
        f'<p class="url">{escape(url)}</p>'
        f"<p>{escape(text)}</p>"
        '<p class="hint">Pressione F5 para tentar novamente.</p>'
        f'<p class="code">Código: {escape(error_string)}</p>'
    )
    return _page(title, body)
