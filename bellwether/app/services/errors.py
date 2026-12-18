class ServiceError(Exception):
    """Base class for errors raised by the business layer."""


class NotFound(ServiceError):
    pass


class PermissionDenied(ServiceError):
    pass


class ValidationFailed(ServiceError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
