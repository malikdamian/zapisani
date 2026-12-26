"""Answers of the public page that it can tell apart by a code: ``{"detail": …, "code": …}``."""

from rest_framework import status
from rest_framework.exceptions import APIException


class PublicRefused(APIException):
    def __init__(
        self, code: str, detail: str, status_code: int = status.HTTP_400_BAD_REQUEST
    ) -> None:
        self.status_code = status_code
        super().__init__({"detail": detail, "code": str(code)})
