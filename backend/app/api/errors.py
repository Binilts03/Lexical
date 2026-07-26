"""Single translation layer from typed domain errors to HTTP responses."""

from __future__ import annotations

from fastapi import HTTPException, status

from app.domain.exceptions import DomainConflictError, DomainError, EntityNotFoundError


def http_error_for(exc: DomainError) -> HTTPException:
    """Map a typed domain error to the matching HTTP status.

    - EntityNotFoundError -> 404
    - DomainConflictError -> 409
    - everything else (DomainValidationError and base DomainError) -> 422
    """
    if isinstance(exc, EntityNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, DomainConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
