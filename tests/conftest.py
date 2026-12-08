"""Ambiente dei test: cartelle temporanee, masterizzatore simulato, client autenticato.

Le costanti di burnarr si leggono dall'ambiente all'import dei moduli, quindi l'ambiente si prepara qui, prima che
i test importino `app`.
"""
from __future__ import annotations

import os
import secrets
import shutil
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(tempfile.mkdtemp(prefix="burnarr-test-"))
FAKE_DRIVE = ROOT / "drive"
ISO_LIBRARY = ROOT / "iso"
for d in (FAKE_DRIVE, ISO_LIBRARY):
    d.mkdir()

ADMIN = ("test", secrets.token_hex(16))

# Capacità dei dischi vuoti del simulatore (le "Free Blocks" di fake-drive/dvd+rw-mediainfo).
CD_CAPACITY = 359846 * 2048
DVD_CAPACITY = 2295104 * 2048

os.environ.update(
    ADMIN_USER=ADMIN[0],
    ADMIN_PASSWORD=ADMIN[1],
    DRIVE_DEVICE=str(FAKE_DRIVE / "sr0"),
    FAKE_DRIVE_DIR=str(FAKE_DRIVE),
    FAKE_DRIVE_DELAY="0",
    STAGING_DIR=str(ROOT / "staging"),
    UPLOAD_DIR=str(ROOT / "uploads"),
    ISO_LIBRARY=str(ISO_LIBRARY),
    BURN_LOG_DIR=str(ROOT / "logs"),
    HISTORY_DB=str(ROOT / "history.db"),
    PATH=f"{Path(__file__).parent / 'fake-drive'}{os.pathsep}{os.environ['PATH']}",
)

from fastapi.testclient import TestClient  # noqa: E402

from app import drive as app_drive  # noqa: E402
from app.main import app  # noqa: E402

FINAL_STATES = {"done", "error", "cancelled"}


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(ROOT, ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        c.auth = ADMIN
        yield c


@pytest.fixture
def anonymous():
    # Senza `with`: niente lifespan, che legherebbe il manager a un altro event loop.
    return TestClient(app)


class Drive:
    """Il masterizzatore simulato: si inserisce un disco scrivendo lo stato."""

    device = FAKE_DRIVE / "sr0"
    calls = FAKE_DRIVE / "calls"

    def insert(self, state: str) -> None:
        (FAKE_DRIVE / "state").write_text(state + "\n")
        # burnarr tiene lo stato letto per qualche secondo; nei test il disco cambia subito.
        app_drive.invalidate_status()

    @property
    def state(self) -> str:
        return (FAKE_DRIVE / "state").read_text().strip()

    @property
    def reads(self) -> int:
        """Quante volte burnarr ha interrogato il drive con dvd+rw-mediainfo."""
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0


def _wait(client: TestClient, done, timeout: float) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get("/api/status").json()["job"]
        if done(job):
            return job
        time.sleep(0.05)
    raise AssertionError(f"job non finito entro {timeout} secondi: {job}")


@pytest.fixture
def drive(client):
    d = Drive()
    d.insert("empty")
    d.device.write_bytes(b"")
    d.calls.unlink(missing_ok=True)
    yield d
    # Un test fallito può lasciare un job attivo: lo si lascia finire, così non ricade sui test seguenti.
    _wait(client, lambda job: not job or job["status"] in FINAL_STATES, timeout=120)


@pytest.fixture
def wait_for_job(client):
    def wait(job_id: str, timeout: float = 30) -> dict:
        """Attende la fine del job `job_id` e ne restituisce l'ultimo stato."""
        return _wait(client, lambda job: job and job["id"] == job_id and job["status"] in FINAL_STATES, timeout)

    return wait
