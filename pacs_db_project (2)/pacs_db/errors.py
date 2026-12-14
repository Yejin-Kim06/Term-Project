"""PACS 데이터 계층에서 쓰는 오류. 화면에서는 str(error)를 그대로 안내문으로 쓸 수 있습니다."""


class PacsError(Exception):
    code = "error"


class PermissionDenied(PacsError):
    code = "permission-denied"


class InvalidInput(PacsError):
    code = "invalid-input"


class InvalidTransition(PacsError):
    code = "invalid-transition"


class NotFound(PacsError):
    code = "not-found"


class Duplicate(PacsError):
    code = "duplicate"


class AuthError(PacsError):
    code = "auth-error"
