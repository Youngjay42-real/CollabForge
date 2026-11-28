from typing import Any


class ApiError(Exception):
    def __init__(
        self, code: str, message: str, status: int = 422, details: Any = None
    ) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.details = (
            code,
            message,
            status,
            details,
        )


def require(condition: object, code: str, message: str, status: int = 422) -> None:
    if not condition:
        raise ApiError(code, message, status)
