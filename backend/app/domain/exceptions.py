"""Typed domain exceptions shared across application services.

These subclass ``ValueError`` so existing ``except ValueError`` handlers keep
working while API layers can map them to precise HTTP statuses via
``app.api.errors.http_error_for``.
"""

from __future__ import annotations


class DomainError(ValueError):
    """Base class for errors raised by application/domain services."""


class EntityNotFoundError(DomainError):
    """A scoped entity (engagement, ingestion, classification, ...) was not found."""


class DomainValidationError(DomainError):
    """The request is well-formed but violates a domain rule."""


class DomainConflictError(DomainError):
    """The request conflicts with the current state of the resource."""
