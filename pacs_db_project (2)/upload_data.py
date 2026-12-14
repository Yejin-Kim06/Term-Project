
from pathlib import Path
import csv
import firebase_admin
from firebase_admin import credentials, firestore

# 1. 파일 경로 설정
BASE_DIR = Path(__file__).resolve().parent

CSV_PATH = BASE_DIR / "selected_50.csv"

# 실제 서비스 계정 키 파일 경로로 수정
KEY_PATH = Path(r"C:\keys\term-project-73cf4-firebase-adminsdk-fbsvc-4df6cbbf74.json")

# 2. Firebase 연결
cred = credentials.Certificate(str(KEY_PATH))
firebase_admin.initialize_app(cred)

db = firestore.client()

# 3. CSV 파일 읽기
with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    rows = list(reader)

# 4. Firestore에 등록
success_count = 0

for row in rows:
    patient_id = row["patientId"]
    file_path = Path(row["file_path"])

    if not file_path.is_file():
        print(f"파일 없음: {file_path}")
        continue

    data = {
        "patient_id": patient_id,
        "exam_type": "XR",
        "image_format": "DICOM",
        "file_name": file_path.name,
        "upload_status": "not_uploaded"
    }

    db.collection("images").document(patient_id).set(
        data, merge=True
    )

    success_count += 1
    print(f"등록 완료: {patient_id}")

print(f"\nFirestore 등록 완료: {success_count}개")
