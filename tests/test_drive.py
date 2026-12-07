import pytest

from conftest import CD_CAPACITY, DVD_CAPACITY


@pytest.mark.parametrize(
    "disc, state, family, capacity",
    [
        ("empty", "empty", None, None),
        ("dvd", "blank", "dvd", DVD_CAPACITY),
        ("cd-mediainfo", "blank", "cd", CD_CAPACITY),
        # Se dvd+rw-mediainfo non riconosce il CD, burnarr passa a wodim e la capacità non è nota.
        ("cd-wodim", "blank", "cd", None),
    ],
)
def test_lo_stato_del_drive_dipende_dal_disco(client, drive, disc, state, family, capacity):
    drive.insert(disc)
    d = client.get("/api/status").json()["drive"]
    assert (d["state"], d["family"], d["capacity_bytes"]) == (state, family, capacity)


@pytest.mark.parametrize("disc", ["data-dvd", "data-cd-wodim"])
def test_un_disco_scritto_non_e_masterizzabile(client, drive, disc):
    drive.device.write_bytes(b"\0" * 4096)
    drive.insert(disc)
    d = client.get("/api/status").json()["drive"]
    assert d["state"] == "has_data"
    assert d["writable"] is False


def test_l_espulsione_svuota_il_drive(client, drive):
    drive.insert("dvd")
    assert client.post("/api/disc/eject").json() == {"ok": True}
    assert drive.state == "empty"
    assert client.get("/api/status").json()["drive"]["state"] == "empty"


def test_lo_stato_del_drive_si_legge_una_volta_per_tutti(client, drive):
    drive.insert("dvd")
    for _ in range(5):
        assert client.get("/api/status").json()["drive"]["state"] == "blank"
    assert drive.reads == 1


def test_dopo_l_espulsione_lo_stato_si_rilegge(client, drive):
    drive.insert("dvd")
    assert client.get("/api/status").json()["drive"]["state"] == "blank"
    client.post("/api/disc/eject")
    assert client.get("/api/status").json()["drive"]["state"] == "empty"
