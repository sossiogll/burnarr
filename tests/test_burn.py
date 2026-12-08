import os
import subprocess

from conftest import CD_CAPACITY, ISO_LIBRARY

from app import staging


def _burned(client, history_id):
    return next(b for b in client.get("/api/history").json()["burns"] if b["id"] == history_id)


def test_un_iso_caricato_si_masterizza_su_dvd_e_si_verifica(client, drive, wait_for_job):
    image = os.urandom(3 * 2048 + 100)
    up = client.post("/api/upload", files={"file": ("prova.iso", image)}).json()
    drive.insert("dvd")

    r = client.post("/api/burn", json={"source_path": up["path"], "verify": True, "eject": True})
    assert r.status_code == 200
    job = wait_for_job(r.json()["job"]["id"])

    assert job["status"] == "done", job["error"]
    assert job["media_family"] == "dvd"
    assert drive.device.read_bytes() == image
    assert drive.state == "empty"
    assert _burned(client, job["history_id"])["status"] == "done"


def test_una_scrittura_sbagliata_fa_fallire_la_verifica(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setenv("FAKE_DRIVE_CORRUPT", "1")
    ISO_LIBRARY.joinpath("da-verificare.iso").write_bytes(b"\0" * 4096)
    drive.insert("dvd")

    job_id = client.post("/api/burn", json={"source_path": "iso/da-verificare.iso", "verify": True}).json()["job"]["id"]
    job = wait_for_job(job_id)

    assert job["status"] == "error"
    assert job["error"].startswith("Verifica fallita")
    assert _burned(client, job["history_id"])["status"] == "error"


def test_i_file_caricati_diventano_un_cd_con_etichetta(client, drive, wait_for_job):
    sid = client.post("/api/staging/new").json()["staging_id"]
    client.post(f"/api/staging/{sid}/file", files={"file": ("a.txt", b"uno")})
    client.post(f"/api/staging/{sid}/file", files={"file": ("b.txt", b"due")}, data={"relpath": "cartella/b.txt"})
    drive.insert("cd-wodim")

    payload = {"staging_id": sid, "label": "prova disco", "verify": True, "eject": False}
    r = client.post("/api/burn-from-files", json=payload)
    assert r.status_code == 200
    job = wait_for_job(r.json()["job"]["id"])

    assert job["status"] == "done", job["error"]
    assert job["media_family"] == "cd"
    assert drive.state == "data-cd-wodim"
    iso = str(drive.device)
    assert "Volume id: PROVA_DISCO" in _isoinfo("-d", "-i", iso)
    assert set(_isoinfo("-R", "-f", "-i", iso).split()) == {"/a.txt", "/cartella", "/cartella/b.txt"}
    # Dopo la masterizzazione la sessione di staging non c'è più.
    assert client.get(f"/api/staging/{sid}").status_code == 404


def test_senza_un_disco_vergine_non_si_masterizza(client, drive):
    ISO_LIBRARY.joinpath("piccola.iso").write_bytes(b"\0" * 2048)
    r = client.post("/api/burn", json={"source_path": "iso/piccola.iso"})
    assert r.status_code == 400
    assert "Drive non pronto" in r.json()["error"]
    assert client.get("/api/status").json()["drive"]["state"] == "empty"


def test_un_iso_piu_grande_del_disco_e_rifiutata(client, drive):
    _sparse(ISO_LIBRARY / "grande.iso", CD_CAPACITY + 1)
    drive.insert("cd-mediainfo")
    r = client.post("/api/burn", json={"source_path": "iso/grande.iso"})
    assert r.status_code == 400
    assert "più grande della capacità" in r.json()["error"]
    assert drive.state == "cd-mediainfo"


def test_i_file_oltre_il_92_per_cento_del_disco_sono_rifiutati(client, drive):
    sid = client.post("/api/staging/new").json()["staging_id"]
    client.post(f"/api/staging/{sid}/file", files={"file": ("a.bin", b"x")})
    _sparse(staging.session_dir(sid) / "a.bin", int(CD_CAPACITY * 0.92) + 1)
    drive.insert("cd-mediainfo")

    r = client.post("/api/burn-from-files", json={"staging_id": sid})
    assert r.status_code == 400
    assert "troppo spazio" in r.json()["error"]
    client.delete(f"/api/staging/{sid}")


def test_una_seconda_masterizzazione_mentre_la_prima_e_in_corso_e_409(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setenv("FAKE_DRIVE_DELAY", "0.1")
    ISO_LIBRARY.joinpath("lenta.iso").write_bytes(b"\0" * 2048)
    drive.insert("dvd")

    job_id = client.post("/api/burn", json={"source_path": "iso/lenta.iso", "eject": False}).json()["job"]["id"]
    r = client.post("/api/burn", json={"source_path": "iso/lenta.iso"})
    assert r.status_code == 409
    assert client.post("/api/disc/eject").status_code == 409
    assert wait_for_job(job_id)["status"] == "done"


def test_un_percorso_fuori_dalle_cartelle_e_rifiutato(client, drive):
    r = client.post("/api/burn", json={"source_path": "uploads/../../history.db"})
    assert r.status_code == 400
    assert r.json() == {"error": "Percorso non valido."}


def _sparse(path, size):
    with open(path, "wb") as f:
        f.truncate(size)


def _isoinfo(*args):
    return subprocess.run(["isoinfo", *args], check=True, capture_output=True, text=True).stdout
