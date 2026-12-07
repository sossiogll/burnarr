import pytest
from fastapi.testclient import TestClient

from conftest import ADMIN
from app.main import app


@pytest.mark.parametrize("auth", [None, (ADMIN[0], "sbagliata"), ("altro", ADMIN[1])])
def test_senza_credenziali_valide_la_risposta_e_401(anonymous, auth):
    r = anonymous.get("/api/status", auth=auth)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Basic"
    assert r.json()["error"]["code"] == "unauthorized"


def test_con_le_credenziali_dell_admin_risponde(client, drive):
    assert client.get("/api/status").status_code == 200


@pytest.mark.parametrize("missing", ["ADMIN_USER", "ADMIN_PASSWORD"])
@pytest.mark.parametrize("value", [None, "  "])
def test_senza_credenziali_configurate_il_servizio_non_parte(monkeypatch, missing, value):
    if value is None:
        monkeypatch.delenv(missing)
    else:
        monkeypatch.setenv(missing, value)
    with pytest.raises(RuntimeError, match=missing):
        with TestClient(app):
            pass
