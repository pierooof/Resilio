import json
from urllib.error import HTTPError

import pytest

from resilio.extensions import db, mail
from resilio.models import Usuario
from resilio.services import correo
from resilio.services.correo import CorreoError, enviar

from .test_app import PASS, usuario


class Respuesta:
    def __init__(self, cuerpo=b'{"id": "abc-123"}'):
        self.cuerpo = cuerpo

    def read(self, *_):
        return self.cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def api(app, monkeypatch):
    """Config de Resend + urlopen falso que guarda la petición."""
    app.config.update(MAIL_SERVER="smtp.resend.com", MAIL_PASSWORD="re_clave_de_prueba",
                      MAIL_DEFAULT_SENDER="no-reply@notifications.pierooof.dev")
    vistas = []
    monkeypatch.setattr(correo, "urlopen", lambda req, timeout: vistas.append((req, timeout)) or Respuesta())
    return vistas


def test_con_resend_usa_la_api_https_con_timeout(api):
    assert enviar("a@x.com", "Asunto", "Cuerpo") == "abc-123"
    (req, timeout), = api
    assert req.full_url == "https://api.resend.com/emails" and req.get_method() == "POST" and timeout == 10
    assert req.get_header("Authorization") == "Bearer re_clave_de_prueba"
    assert json.loads(req.data) == {"from": "no-reply@notifications.pierooof.dev", "to": ["a@x.com"],
                                    "subject": "Asunto", "text": "Cuerpo"}


def test_resend_api_key_tiene_prioridad_sobre_mail_password(app, api):
    app.config["RESEND_API_KEY"] = "re_otra"
    enviar("a@x.com", "A", "B")
    assert api[0][0].get_header("Authorization") == "Bearer re_otra"


def test_errores_de_la_api_se_convierten_en_correoerror(api, monkeypatch):
    def rechazo(req, timeout):
        raise HTTPError(req.full_url, 403, "Forbidden", {}, __import__("io").BytesIO(b'{"message":"dominio no verificado"}'))

    monkeypatch.setattr(correo, "urlopen", rechazo)
    with pytest.raises(CorreoError, match="403.*dominio no verificado") as e:
        enviar("a@x.com", "A", "B")
    assert "re_clave_de_prueba" not in str(e.value)  # la clave nunca aparece en el error

    monkeypatch.setattr(correo, "urlopen", lambda req, timeout: (_ for _ in ()).throw(TimeoutError("agotado")))
    with pytest.raises(CorreoError, match="No se pudo contactar"):
        enviar("a@x.com", "A", "B")


def test_sin_remitente_falla_claro(app, api):
    app.config["MAIL_DEFAULT_SENDER"] = None
    with pytest.raises(CorreoError, match="MAIL_DEFAULT_SENDER"):
        enviar("a@x.com", "A", "B")


def test_sin_clave_resend_usa_smtp_y_restaura_el_timeout(app):
    import socket

    assert socket.getdefaulttimeout() is None
    with mail.record_messages() as enviados:
        enviar("a@x.com", "Asunto", "Cuerpo")
    assert enviados[0].recipients == ["a@x.com"] and enviados[0].subject == "Asunto"
    assert socket.getdefaulttimeout() is None


def test_recuperar_password_no_se_cae_si_resend_falla(app, client, monkeypatch, api):
    usuario()
    monkeypatch.setattr(correo, "urlopen", lambda req, timeout: (_ for _ in ()).throw(TimeoutError("agotado")))
    r = client.post("/forgot_password", data={"email": "u@x.com"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/login")  # misma respuesta que si todo fuera bien


def test_recuperar_password_envia_por_la_api(app, client, api):
    usuario()
    client.post("/forgot_password", data={"email": "u@x.com"})
    cuerpo = json.loads(api[0][0].data)
    assert cuerpo["to"] == ["u@x.com"] and "/reset_password/" in cuerpo["text"]
