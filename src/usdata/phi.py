"""Identifier handling for DICOM inputs.

Identifying DICOM tags are detected, counted and never copied into the database, the
manifests or the stored images. Patient identifiers are replaced by a salted pseudonym.
Burned-in pixel annotations are NOT detected (see docs/limitations.md).
"""

from __future__ import annotations

import hashlib
import hmac
import os

IDENTIFIER_TAGS = (
    "PatientName",
    "PatientID",
    "PatientBirthDate",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "OtherPatientIDs",
    "InstitutionName",
    "InstitutionAddress",
    "ReferringPhysicianName",
    "PerformingPhysicianName",
    "OperatorsName",
)

_DEV_SALT = "usdata-development-salt"


def find_identifiers(ds) -> list[str]:
    """Return the names of identifying tags that carry a non-empty value."""
    found = []
    for name in IDENTIFIER_TAGS:
        value = getattr(ds, name, None)
        if value not in (None, "", [], b""):
            if str(value).strip():
                found.append(name)
    return found


def salt() -> str:
    return os.environ.get("USDATA_SALT", _DEV_SALT)


def pseudonymise(patient_id: str | None, salt_value: str | None = None) -> str | None:
    """Stable, non-reversible patient pseudonym. Set USDATA_SALT outside development."""
    if not patient_id:
        return None
    key = (salt_value or salt()).encode()
    digest = hmac.new(key, str(patient_id).encode(), hashlib.sha256).hexdigest()
    return "p_" + digest[:12]
