import pytest

from conftest import ADMIN


@pytest.mark.parametrize("auth", [None, (ADMIN[0], "sbagliata"), ("altro", ADMIN[1])])
def test_senza_credenziali_valide_la_risposta_e_401(anonymous, auth):
    r = anonymous.get("/api/status", auth=auth)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Basic"


def test_con_le_credenziali_dell_admin_risponde(client, drive):
    assert client.get("/api/status").status_code == 200
