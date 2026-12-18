"""Read-only integration adapters connecting Member 4 to the existing Internship Portal."""

from automation_certificates.integration.data_adapter import (
    InternshipDataAdapter,
    PortalInternshipRecord,
)

__all__ = ["InternshipDataAdapter", "PortalInternshipRecord"]
