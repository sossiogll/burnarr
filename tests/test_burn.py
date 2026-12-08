import os
import subprocess
import time

from conftest import CD_CAPACITY, ISO_LIBRARY

from app import staging


def _burned(client, history_id):
    return next(b for b in client.get("/api/history").json()["burns"] if b["id"] == history_id)


def _staging_with_files(client, files):
    sid = client.post("/api/staging/new").json()["staging_id"]
    for name, data in files.items():
        client.post(f"/api/staging/{sid}/file", files={"file": (os.path.basename(name), data)}, data={"relpath": name})
    return sid


def _wait_status(client, status, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get("/api/status").json()["job"]
        if job and job["status"] == status:
            return job
        time.sleep(0.02)
    raise AssertionError(f"il job non è arrivato a {status!r}: {job}")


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
    burned = _burned(client, job["history_id"])
    assert (burned["status"], burned["error_code"]) == ("done", None)


def test_una_scrittura_sbagliata_fa_fallire_la_verifica(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setenv("FAKE_DRIVE_CORRUPT", "1")
    ISO_LIBRARY.joinpath("da-verificare.iso").write_bytes(b"\0" * 4096)
    drive.insert("dvd")

    job_id = client.post("/api/burn", json={"source_path": "iso/da-verificare.iso", "verify": True}).json()["job"]["id"]
    job = wait_for_job(job_id)

    assert (job["status"], job["error_code"]) == ("error", "verify_failed")
    assert job["error"].startswith("Verifica fallita")
    burned = _burned(client, job["history_id"])
    assert (burned["status"], burned["error_code"]) == ("error", "verify_failed")


def test_i_file_caricati_diventano_un_cd_con_etichetta(client, drive, wait_for_job):
    sid = _staging_with_files(client, {"a.txt": b"uno", "cartella/b.txt": b"due"})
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


def test_un_errore_non_cancella_i_file_caricati(client, drive, wait_for_job, monkeypatch):
    sid = _staging_with_files(client, {"a.txt": b"uno", "cartella/b.txt": b"due"})
    before = client.get(f"/api/staging/{sid}").json()["files"]
    drive.insert("dvd")

    monkeypatch.setenv("FAKE_DRIVE_CORRUPT", "1")
    job_id = client.post("/api/burn-from-files", json={"staging_id": sid, "verify": True}).json()["job"]["id"]
    assert wait_for_job(job_id)["error_code"] == "verify_failed"
    assert client.get(f"/api/staging/{sid}").json()["files"] == before

    # Con un disco nuovo si riprova senza ricaricare nulla.
    monkeypatch.delenv("FAKE_DRIVE_CORRUPT")
    drive.insert("dvd")
    job_id = client.post("/api/burn-from-files", json={"staging_id": sid, "verify": True}).json()["job"]["id"]
    assert wait_for_job(job_id)["status"] == "done"


def test_annullare_durante_la_creazione_dell_iso_chiude_il_job(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setenv("FAKE_ISO_DELAY", "30")
    sid = _staging_with_files(client, {"a.txt": b"uno"})
    drive.insert("dvd")

    job_id = client.post("/api/burn-from-files", json={"staging_id": sid}).json()["job"]["id"]
    _wait_status(client, "building")
    assert client.post("/api/burn/cancel").json() == {"ok": True}

    job = wait_for_job(job_id, timeout=5)
    assert job["status"] == "cancelled"
    assert _burned(client, job["history_id"])["status"] == "cancelled"
    # Il drive è di nuovo libero e i file sono ancora lì.
    monkeypatch.delenv("FAKE_ISO_DELAY")
    assert client.get(f"/api/staging/{sid}").json()["files"][0]["name"] == "a.txt"
    job_id = client.post("/api/burn-from-files", json={"staging_id": sid}).json()["job"]["id"]
    assert wait_for_job(job_id)["status"] == "done"


def test_annullare_durante_la_scrittura_chiude_il_job(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setenv("FAKE_DRIVE_DELAY", "1")
    ISO_LIBRARY.joinpath("da-annullare.iso").write_bytes(b"\0" * 2048)
    drive.insert("dvd")

    job_id = client.post("/api/burn", json={"source_path": "iso/da-annullare.iso"}).json()["job"]["id"]
    _wait_status(client, "burning")
    assert client.post("/api/burn/cancel").json() == {"ok": True}
    assert wait_for_job(job_id, timeout=5)["status"] == "cancelled"


def test_annullare_senza_un_job_e_409(client, drive):
    r = client.post("/api/burn/cancel")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "no_job")


def test_senza_un_disco_vergine_non_si_masterizza(client, drive):
    ISO_LIBRARY.joinpath("piccola.iso").write_bytes(b"\0" * 2048)
    r = client.post("/api/burn", json={"source_path": "iso/piccola.iso"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "no_medium")

    drive.device.write_bytes(b"\0" * 2048)
    drive.insert("data-dvd")
    r = client.post("/api/burn", json={"source_path": "iso/piccola.iso"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "medium_not_writable")


def test_un_iso_piu_grande_del_disco_e_rifiutata(client, drive):
    _sparse(ISO_LIBRARY / "grande.iso", CD_CAPACITY + 1)
    drive.insert("cd-mediainfo")
    r = client.post("/api/burn", json={"source_path": "iso/grande.iso"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "does_not_fit")
    assert "più grande della capacità" in r.json()["error"]["message"]
    assert drive.state == "cd-mediainfo"


def test_i_file_oltre_il_92_per_cento_del_disco_sono_rifiutati(client, drive):
    sid = _staging_with_files(client, {"a.bin": b"x"})
    _sparse(staging.session_dir(sid) / "a.bin", int(CD_CAPACITY * 0.92) + 1)
    drive.insert("cd-mediainfo")

    r = client.post("/api/burn-from-files", json={"staging_id": sid})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "does_not_fit")
    client.delete(f"/api/staging/{sid}")


def test_una_seconda_masterizzazione_mentre_la_prima_e_in_corso_e_409(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setenv("FAKE_DRIVE_DELAY", "0.1")
    ISO_LIBRARY.joinpath("lenta.iso").write_bytes(b"\0" * 2048)
    drive.insert("dvd")

    job_id = client.post("/api/burn", json={"source_path": "iso/lenta.iso", "eject": False}).json()["job"]["id"]
    for r in (client.post("/api/burn", json={"source_path": "iso/lenta.iso"}), client.post("/api/disc/eject")):
        assert (r.status_code, r.json()["error"]["code"]) == (409, "drive_busy")
    assert wait_for_job(job_id)["status"] == "done"


def test_un_percorso_fuori_dalle_cartelle_e_rifiutato(client, drive):
    r = client.post("/api/burn", json={"source_path": "uploads/../../history.db"})
    assert r.status_code == 422
    assert r.json() == {"error": {"code": "invalid_request", "message": "Percorso non valido."}}


def _sparse(path, size):
    with open(path, "wb") as f:
        f.truncate(size)


def _isoinfo(*args):
    return subprocess.run(["isoinfo", *args], check=True, capture_output=True, text=True).stdout
