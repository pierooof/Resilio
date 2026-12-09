"""Envío de correo.

Railway bloquea el SMTP saliente en los planes Free, Trial y Hobby (la conexión se queda colgada),
y recomienda la API HTTPS del proveedor de correo. Con clave de Resend se usa su API (puerto 443);
sin ella se cae a Flask-Mail/SMTP, pero siempre con tiempo máximo para no colgar la petición web.
"""
import json
import logging
import socket
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from flask import current_app
from flask_mail import Message

from ..extensions import mail

API_RESEND = "https://api.resend.com/emails"
TIMEOUT = 10  # segundos
log = logging.getLogger(__name__)


class CorreoError(RuntimeError):
    pass


def _clave_resend():
    cfg = current_app.config
    if cfg.get("RESEND_API_KEY"):
        return cfg["RESEND_API_KEY"]
    if cfg.get("MAIL_SERVER") == "smtp.resend.com":  # la contraseña SMTP de Resend es la misma API key
        return cfg.get("MAIL_PASSWORD")
    return None


def _por_api(clave, destino, asunto, cuerpo):
    remitente = current_app.config.get("MAIL_DEFAULT_SENDER")
    if not remitente:
        raise CorreoError("MAIL_DEFAULT_SENDER sin definir")
    peticion = Request(
        API_RESEND,
        data=json.dumps({"from": remitente, "to": [destino], "subject": asunto, "text": cuerpo}).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {clave}", "Content-Type": "application/json", "User-Agent": "resilio/1.0"},
    )
    try:
        with urlopen(peticion, timeout=TIMEOUT) as respuesta:
            return json.load(respuesta).get("id")
    except HTTPError as e:  # el cuerpo de error de Resend no incluye la clave
        raise CorreoError(f"Resend respondió {e.code}: {e.read(300).decode(errors='replace')}") from None
    except OSError as e:  # sin red, DNS, tiempo agotado...
        raise CorreoError(f"No se pudo contactar con Resend: {e}") from None


def enviar(destino, asunto, cuerpo):
    """Envía un correo de texto. Lanza CorreoError (API) u otra excepción (SMTP) si falla."""
    clave = _clave_resend()
    if clave:
        return _por_api(clave, destino, asunto, cuerpo)
    # ponytail: tiempo máximo global del socket; vale con gunicorn sync (un hilo por worker)
    antes = socket.getdefaulttimeout()
    socket.setdefaulttimeout(TIMEOUT)
    try:
        mail.send(Message(asunto, recipients=[destino], body=cuerpo))
    finally:
        socket.setdefaulttimeout(antes)
