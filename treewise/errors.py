"""Domain errors.

The domain modules raise these; the Flask layer maps them to JSON responses.
"""


class AppError(Exception):
    status = 500

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidInput(AppError):
    status = 400


class Unauthorized(AppError):
    status = 401


class Forbidden(AppError):
    status = 403


class NotFound(AppError):
    status = 404


class Conflict(AppError):
    status = 409


class UpstreamError(AppError):
    status = 502


class StorageError(AppError):
    status = 500
