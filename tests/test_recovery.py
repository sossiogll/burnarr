"""Ciò che resta dopo un riavvio o una sessione abbandonata non resta per sempre."""
import os
import time

from fastapi.testclient import TestClient

from app import history, staging
from app.main import app


def _old(path, age):
    t = time.time() - age
    os.utime(path, (t, t))


def test_dopo_un_riavvio_le_masterizzazioni_interrotte_sono_chiuse(client, drive):
    burn_id = history.add_burn(
        started_at="2026-12-07T10:00:00+00:00", source_file="interrotta.iso", media_type="DVD+R",
        speed="auto", verify=False, eject=True, status="burning",
    )
    with TestClient(app):
        pass
    burned = history.get_burn(burn_id)
    assert (burned["status"], burned["error_code"]) == ("error", "interrupted")
    assert burned["ended_at"]


def test_la_pulizia_toglie_le_sessioni_scadute_anche_senza_marcatore(client, drive, monkeypatch):
    monkeypatch.setattr(staging, "TTL_SECONDS", 60)
    fresh = client.post("/api/staging/new").json()["staging_id"]
    expired = client.post("/api/staging/new").json()["staging_id"]
    staging.session_dir(expired).joinpath(".created").write_text(str(int(time.time()) - 120))
    # Una cartella rimasta senza marcatore (versioni precedenti, o un crash) vale per la sua data.
    orphan = staging.STAGING_ROOT / "orfana000001"
    orphan.mkdir()
    orphan.joinpath("file.bin").write_bytes(b"x")
    _old(orphan, 120)

    assert staging.cleanup_stale() == 2
    assert client.get(f"/api/staging/{fresh}").status_code == 200
    assert client.get(f"/api/staging/{expired}").status_code == 404
    assert not orphan.exists()
    client.delete(f"/api/staging/{fresh}")


def test_la_pulizia_non_tocca_i_file_di_una_masterizzazione_in_corso(client, drive, wait_for_job, monkeypatch):
    monkeypatch.setattr(staging, "TTL_SECONDS", 60)
    monkeypatch.setenv("FAKE_ISO_DELAY", "1")
    sid = client.post("/api/staging/new").json()["staging_id"]
    client.post(f"/api/staging/{sid}/file", files={"file": ("a.txt", b"uno")})
    staging.session_dir(sid).joinpath(".created").write_text(str(int(time.time()) - 120))
    drive.insert("dvd")

    job_id = client.post("/api/burn-from-files", json={"staging_id": sid}).json()["job"]["id"]
    assert staging.cleanup_stale() == 0
    assert wait_for_job(job_id)["status"] == "done"


def test_una_rotta_che_non_esiste_risponde_con_un_codice(client):
    r = client.get("/api/non-esiste")
    assert (r.status_code, r.json()["error"]["code"]) == (404, "not_found")


def test_lo_storico_di_prima_riceve_la_colonna_error_code_dopo_una_copia(tmp_path, monkeypatch):
    import sqlite3

    old = tmp_path / "history.db"
    with sqlite3.connect(old) as conn:
        conn.execute(
            "CREATE TABLE burns (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, ended_at TEXT,"
            " source_file TEXT NOT NULL, media_type TEXT, speed TEXT, verify INTEGER NOT NULL DEFAULT 0,"
            " eject INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL, duration_sec INTEGER, log_path TEXT, error TEXT)"
        )
        conn.execute("INSERT INTO burns (started_at, source_file, status) VALUES ('2026-12-01', 'vecchia.iso', 'done')")
    monkeypatch.setattr(history, "DB_PATH", str(old))
    monkeypatch.setattr(history, "_initialized", False)

    history.init_db()

    assert history.get_burn(1)["error_code"] is None
    backups = list(tmp_path.glob("history.db.bak-*"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as conn:
        assert "error_code" not in {r[1] for r in conn.execute("PRAGMA table_info(burns)")}
    monkeypatch.setattr(history, "_initialized", False)
    history.init_db()
    assert len(list(tmp_path.glob("history.db.bak-*"))) == 1
