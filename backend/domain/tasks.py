from core.errors import DomainError
from domain import reference_batches, studies


def run(conn, kind, payload):
    if kind == studies.JOB:
        return studies.reconstruct(conn, payload)
    if kind == reference_batches.VALIDATION_JOB:
        return reference_batches.run_validation_job(conn, payload)
    raise DomainError(404, f"Unrecognized screen study kind: {kind}")
