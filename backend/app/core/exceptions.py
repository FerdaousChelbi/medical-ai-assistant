"""Domain exceptions mapped to HTTP responses in `app.main`."""

from __future__ import annotations


class AppError(Exception):
    """Base class for expected application errors."""

    status_code: int = 400
    code: str = "app_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ValidationFailedError(AppError):
    status_code = 422
    code = "validation_failed"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


class LLMError(AppError):
    """Raised when an LLM call fails or returns unusable output."""

    status_code = 502
    code = "llm_error"


class ExternalAPIError(AppError):
    """Raised when PubMed / Europe PMC calls fail."""

    status_code = 502
    code = "external_api_error"
