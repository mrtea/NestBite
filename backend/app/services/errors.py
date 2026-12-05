"""Fachliche Fehler. Die API-Schicht übersetzt sie in HTTP-Statuscodes."""


class DomainError(Exception):
    status_code = 400

    def __init__(self, message: str, **details):
        super().__init__(message)
        self.message = message
        self.details = details


class NotFound(DomainError):
    status_code = 404


class Forbidden(DomainError):
    status_code = 403


class Conflict(DomainError):
    status_code = 409


class Unavailable(DomainError):
    status_code = 503
