"""HTTP Basic auth via environment variables."""
from __future__ import annotations

import os
import secrets

from fastapi import Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .errors import BurnarrError

security = HTTPBasic()


def _expected_credentials() -> tuple[str, str]:
    user = os.environ.get("ADMIN_USER", "").strip()
    password = os.environ.get("ADMIN_PASSWORD", "").strip()
    return user, password


def check_configured() -> None:
    """All'avvio: senza credenziali dell'admin burnarr non parte."""
    missing = [name for name, value in zip(("ADMIN_USER", "ADMIN_PASSWORD"), _expected_credentials()) if not value]
    if missing:
        raise RuntimeError(f"Credenziali mancanti: {', '.join(missing)}. burnarr non parte senza.")


def require_auth(
    credentials: HTTPBasicCredentials = Depends(security),
) -> str:
    expected_user, expected_password = _expected_credentials()

    # L'avvio le ha già controllate: se mancano qui, si rifiuta comunque.
    if not expected_user or not expected_password:
        raise BurnarrError("internal_error", "ADMIN_USER/ADMIN_PASSWORD non configurati sul server.")

    user_ok = secrets.compare_digest(credentials.username, expected_user)
    pass_ok = secrets.compare_digest(credentials.password, expected_password)

    if not (user_ok and pass_ok):
        raise BurnarrError("unauthorized", "Credenziali non valide.")

    return credentials.username
