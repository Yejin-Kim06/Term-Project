
from pathlib import Path
from tkinter import Tk, filedialog
import random
import csv

# 폴더 선택 창
root = Tk()
root.withdraw()

selected_folder = filedialog.askdirectory(
    title="stage_2_train_images 폴더를 선택하세요"
)

if not selected_folder:
    print("폴더 선택이 취소되었습니다.")
    raise SystemExit

IMAGE_DIR = Path(selected_folder)

print("선택한 폴더:", IMAGE_DIR)

# DCM 파일 검색
dcm_files = [
    f for f in IMAGE_DIR.rglob("*")
    if f.is_file() and f.suffix.lower() == ".dcm"
]

print("발견한 DCM 파일:", len(dcm_files))

# 50개 이상인지 확인
if len(dcm_files) < 50:
    print("DCM 파일이 50개보다 적습니다.")
    raise SystemExit

# 무작위 50개 선택
random.seed(42)
selected_files = random.sample(dcm_files, 50)

# CSV 파일로 저장
with open("selected_50.csv", "w",
          newline="", encoding="utf-8-sig") as f:

    writer = csv.writer(f)
    writer.writerow(["patientId", "file_path"])

    for file in selected_files:
        writer.writerow([file.stem, str(file.resolve())])

print("50개 선택 완료!")
print("selected_50.csv 저장 완료!")
