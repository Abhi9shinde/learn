class ServiceError(Exception):
    """Base error for application service operations."""


class NotFoundError(ServiceError):
    """Raised when a requested record does not exist."""


class ConflictError(ServiceError):
    """Raised when an update uses an outdated record version."""


class ValidationError(ServiceError):
    """Raised when service-level business input is invalid."""


class PermissionError(ServiceError):
    """Raised when an operation crosses a configured access boundary."""
