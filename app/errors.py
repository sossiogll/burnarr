"""Errori di burnarr: un codice stabile per i client e un messaggio in italiano per l'interfaccia.

I codici delle rotte vengono dall'ADR 0001 di burnarr (§5), più `not_found`, `no_job`, `drive_error` e
`internal_error` per le rotte che l'ADR non elenca. Lo stato HTTP di ognuno sta solo qui.
"""
from __future__ import annotations

STATUS = {
    "unauthorized": 401,
    "not_found": 404,
    "drive_busy": 409,
    "no_job": 409,
    "no_medium": 409,
    "medium_not_writable": 409,
    "does_not_fit": 409,
    "file_too_large": 413,
    "invalid_request": 422,
    "internal_error": 500,
    # Il drive non risponde: si può riprovare.
    "drive_error": 503,
}

# Codici che finiscono solo nello storico e nel job: una masterizzazione fallisce dopo la risposta HTTP.
JOB_CODES = {
    "burn_failed",
    "iso_build_failed",
    "verify_failed",
    "medium_error",
    "permission_denied",
    "interrupted",
}


class BurnarrError(Exception):
    def __init__(self, code: str, message: str) -> None:
        if code not in STATUS and code not in JOB_CODES:
            raise ValueError(f"codice d'errore sconosciuto: {code}")
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status(self) -> int:
        return STATUS[self.code]

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}
