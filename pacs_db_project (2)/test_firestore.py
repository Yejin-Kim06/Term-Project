
from pathlib import Path
import firebase_admin
from firebase_admin import credentials, firestore

KEY_PATH = Path(r"C:\keys\term-project-73cf4-firebase-adminsdk-fbsvc-4df6cbbf74.json")

try:
    cred = credentials.Certificate(str(KEY_PATH))
    app = firebase_admin.initialize_app(cred)
    db = firestore.client()

    # 테스트 문서 등록
    doc_ref = db.collection("test_connection").document("test001")

    doc_ref.set({
        "message": "Firestore 연결 성공!",
        "status": "success"
    })

    # 다시 읽어서 확인
    result = doc_ref.get()

    if result.exists:
        print("Firestore 등록 성공!")
        print(result.to_dict())

except Exception as e:
    print("Firestore 오류 발생:")
    print(type(e).__name__, e)
