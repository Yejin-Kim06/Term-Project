
from pathlib import Path
import firebase_admin
from firebase_admin import credentials, firestore, storage

# 서비스 계정 키 경로
KEY_PATH = Path(r"C:\keys\term-project-73cf4-firebase-adminsdk-fbsvc-4df6cbbf74.json")

# Firebase Storage 버킷 이름
BUCKET_NAME = "Term Project"

# Firebase 초기화
if not firebase_admin._apps:
    cred = credentials.Certificate(str(KEY_PATH))

    firebase_admin.initialize_app(
        cred,
        {
            "storageBucket": BUCKET_NAME
        }
    )

# Firestore와 Storage 객체 생성
db = firestore.client()
bucket = storage.bucket()
