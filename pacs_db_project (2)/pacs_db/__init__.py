from .auth import AuthClient
from .config import connect_firestore, get_setting
from .errors import (AuthError, Duplicate, InvalidInput, InvalidTransition,
                     NotFound, PacsError, PermissionDenied)
from .files import LocalFileStore
from .permissions import ROLE_LABEL, ROLES, STATUS_LABEL, STATUSES, User
from .service import EXAM_TYPES, PacsDB
from .store import FirestoreStore, MemoryStore


def build_pacs_db(data_dir="data"):
    """실제 Firestore와 로컬 파일 저장소로 PacsDB를 만듭니다(배포용)."""
    return PacsDB(FirestoreStore(connect_firestore()), LocalFileStore(data_dir))
