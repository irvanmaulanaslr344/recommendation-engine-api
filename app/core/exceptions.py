from fastapi import status


class AppException(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        # Standarisasi error bisnis agar format JSON konsisten 
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)