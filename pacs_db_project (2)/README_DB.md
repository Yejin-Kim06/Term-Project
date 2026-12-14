# PACS 데이터 계층 (pacs_db)

Streamlit 화면과 영상처리 코드는 `PacsDB` 클래스만 호출합니다.
Firestore에는 케이스·영상 정보·처리 이력·메모를 저장하고, 영상 파일은 `data/`(JCloud 영구 저장 공간)에 저장합니다.

## 1. 설치와 테스트

```
pip install -r requirements.txt
python -m pytest -q          # Firebase 연결 없이 실행됩니다 (메모리 저장소 사용)
```

## 2. Firebase 설정 (한 번만)

1. Firebase 콘솔 > Authentication > 로그인 방법 > 이메일/비밀번호 사용 설정
2. Firestore Database 만들기(서울, 프로덕션 모드), 규칙 탭에 `firestore.rules`를 붙여넣고 게시(전체 차단 규칙)
3. 프로젝트 설정 > 서비스 계정 > 새 비공개 키 생성 -> JSON 파일 다운로드
4. 프로젝트 설정 > 일반 > 웹 앱의 `apiKey` 복사

## 3. 비밀값 넣기

환경 변수(또는 `.streamlit/secrets.toml`)에 아래 두 값을 넣습니다. 저장소에는 올리지 않습니다.

```
FIREBASE_API_KEY=웹 앱 apiKey
FIREBASE_SERVICE_ACCOUNT_JSON={서비스 계정 JSON 파일 내용 전체}
```

로컬에서는 `GOOGLE_APPLICATION_CREDENTIALS=키파일경로` 로도 됩니다.

## 4. 첫 관리자와 테스트 계정

```
python -m pacs_db.cli set-role --email 내이메일@gmail.com --role admin   # 앱에서 먼저 가입한 계정
python -m pacs_db.cli seed-demo --password '12자이상비밀번호'            # 역할별 테스트 계정 3개
```

## 5. 화면에서 쓰는 법 (Streamlit 예시)

```python
import streamlit as st
from pacs_db import AuthClient, PacsDB, build_pacs_db, get_setting, PacsError

@st.cache_resource
def get_db():
    return build_pacs_db("data")          # data/ 는 JCloud 영구 저장 경로로 바꾸세요

db = get_db()
auth = AuthClient(get_setting("FIREBASE_API_KEY"))

# 로그인
if "uid" not in st.session_state:
    email = st.text_input("이메일"); password = st.text_input("비밀번호", type="password")
    if st.button("로그인"):
        try:
            account = auth.sign_in(email, password)
            db.ensure_profile(account["uid"], account["email"])
            st.session_state["uid"] = account["uid"]
            st.rerun()
        except PacsError as error:
            st.error(str(error))
    st.stop()

uid = st.session_state["uid"]
try:
    cases = db.list_cases(uid, status=None, text="흉부")
except PacsError as error:       # 권한·입력 오류는 모두 PacsError, 메시지를 그대로 보여주면 됩니다
    st.error(str(error))
```

## 6. 영상처리 담당자가 쓰는 함수

```python
original = db.read_image(uid, case_id, image_id)            # 원본 바이트 (뷰어/처리 입력)
db.add_run(uid, case_id, image_id,
           algorithm="CLAHE", params={"clip": 2.0, "tile": 8},
           roi={"x": 10, "y": 10, "w": 64, "h": 64},
           features={"mean": 120.5, "var": 33.2, "hist": hist.tolist()},
           result_bytes=png_bytes, request_id=run_key)      # 같은 request_id는 한 번만 기록
runs = db.list_runs(uid, case_id, image_id)                 # 이전 결과·설정 다시 조회
```

- `request_id`는 영문·숫자·-·_ 8~64자입니다. 버튼을 연속으로 눌러도 기록이 중복되지 않습니다.
- Firestore는 배열 안에 배열을 저장할 수 없습니다. 히스토그램은 1차원 리스트로 넘기세요.
- 처리 결과는 `'검토 중'` 상태에서 배정된 검토 담당자만 저장할 수 있습니다.

## 7. Firestore 구조

```
users/{uid}                        role, email, name, created_at
cases/{caseNo}                     case_no, exam_type, exam_date, description, source, source_url, license, is_mock,
                                   status, created_by, assigned_to, created_at, updated_at
cases/{caseNo}/images/{imageId}    filename, file_path, format, size, width, height, sha256, uploaded_by, uploaded_at
cases/{caseNo}/runs/{runId}        image_id, algorithm, params, roi, features, result_path, result_sha256, run_by, run_at
cases/{caseNo}/notes/{noteId}      kind(memo/report), text, run_ids, author, created_at, updated_at, revisions[]
cases/{caseNo}/history/{id}        type(created/assigned/status), from, to, by, reason, at
```

## 8. 역할과 상태 규칙

| 역할 | 할 수 있는 일 |
|---|---|
| registrar(등록 담당자) | 케이스 등록, 본인 케이스에 원본 영상 추가, 본인 케이스 조회 |
| reviewer(검토 담당자) | 배정된 케이스 조회, 검토 시작·보완 요청·완료, 처리 결과·메모·리포트 저장 |
| admin(관리 담당자) | 전체 조회, 검토 담당자 배정, 완료 케이스 재검토(사유·이력 기록), 역할 관리 |

```
접수 --(admin 배정)--> 배정 --(담당 reviewer)--> 검토 중 --(담당 reviewer, 리포트 필요)--> 완료
                                      검토 중 <--> 보완 필요 (담당 reviewer, 사유 필요)
                                      완료 --(admin, 사유 필요)--> 검토 중
```

| 상태 | 허용 동작 |
|---|---|
| 접수/배정/보완 필요 | 원본 영상 추가 |
| 검토 중 | 처리 결과·메모·리포트 저장과 수정 |
| 완료 | 조회만 가능 |

## 9. 권한 구조 (보고서용 설명)

Python 서버가 서비스 계정(Admin SDK)으로 Firestore에 접속하므로 Firestore 규칙은 적용되지 않습니다.
그래서 (1) 규칙은 모든 직접 접속을 차단하고, (2) 모든 권한 검사는 `PacsDB`가 호출마다 users/{uid}의 역할을 다시 읽어 수행합니다.

## 10. 공개 데이터(TCIA 등)를 넣는 방법

DB에는 영상 파일이 아니라 케이스·영상 정보가 저장되고, 영상 파일은 `data/` 폴더에 저장됩니다.

1. **영상 준비**: TCIA에서 받은 DICOM(.dcm)을 PNG로 변환합니다. 시리즈(폴더) 하나에 수백 장이 있으므로
   **시리즈마다 고르게 5장만** 골라 변환하고(기본값), 케이스 목록 초안도 함께 만듭니다.
   ```
   py -m pacs_db.cli dicom-to-png --src dicom_폴더 --dst png_폴더 --draft-csv cases.csv
   ```
   `--max-per-series 10`으로 장수를 바꾸고, `--center 40 --width 400`으로 밝기 범위를 직접 정할 수 있습니다.
   변환은 정보 손실이 있는 처리이므로 보고서에 적으세요.
2. **목록 확인·보완**: 위에서 만든 `cases.csv` 초안(또는 `import_template/cases.csv`)을 열어 빈 칸을 채웁니다.
   초안에는 검사 종류·검사일·설명이 DICOM에서 자동으로 들어가지만 `source_url`, `license`는 **직접 확인해서** 적어야 합니다.
   엑셀에서 저장할 때 형식은 **CSV UTF-8(쉼표로 분리)** 이어야 한글이 깨지지 않습니다.
   `source`, `source_url`, `license`에는 출처와 이용 조건을 적고, `image_files`에는 png_폴더 안 파일 이름을 `;`로 구분해 적습니다.
3. **일괄 등록** (Firebase 키 환경 변수가 설정된 터미널):
   ```
   py -m pacs_db.cli import-cases --csv cases.csv --images png_폴더
   ```
   실행 결과에 케이스별 등록 수와 문제가 출력됩니다. 같은 명령을 다시 실행해도 중복 등록되지 않습니다.

**주의: JCloud 배포.** Firestore 기록은 모두가 공유하지만 영상 파일은 등록한 컴퓨터의 `data/` 폴더에만 생깁니다.
배포 서버에서 영상이 보이려면 같은 `import-cases` 명령을 **JCloud에서도 실행**하거나 `data/` 폴더를 서버로 복사해야 합니다.

### Kaggle 등 PNG/JPEG 데이터를 쓸 때

DICOM 변환은 필요 없습니다. 이미지 폴더로 목록 초안을 만든 뒤 바로 등록합니다.

```
py -m pacs_db.cli draft-csv --images 이미지폴더 --csv cases.csv --exam-type XR --limit 20 ^
    --source "Kaggle: 데이터셋 이름" --source-url "데이터셋 주소" --license "라이선스"
py -m pacs_db.cli import-cases --csv cases.csv --images 이미지폴더
```

- `--limit`: 폴더 전체에서 고르게 고를 영상 수, `--per-case`: 케이스 한 건에 묶을 영상 수(기본 1)
- 검사일 정보가 없는 데이터라 `--exam-date`를 안 주면 오늘 날짜가 들어갑니다(모의 케이스 등록일).
- 데이터셋에 이미 붙은 분류 이름(폴더 이름)은 설명에만 기록되며, 진단 결과로 표현하지 마세요.
- 줄 바꿈 기호는 PowerShell에서는 `^` 대신 백틱(`` ` ``)을 쓰거나 한 줄로 이어서 입력하세요.
