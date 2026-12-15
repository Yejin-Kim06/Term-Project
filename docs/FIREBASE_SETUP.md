# Firebase 연결과 실행 방법 (처음부터 따라하기)

구조: 브라우저 → **Streamlit 앱(`team_main.py`)** → ① Firebase Authentication(로그인, REST) ② Cloud Firestore(케이스·처리 기록, 서비스 계정) ③ `data/` 폴더(영상 파일).
Firestore 규칙은 모든 직접 접속을 막고, 권한 검사는 `PacsDB` 가 호출마다 `users/{uid}` 의 역할을 읽어서 합니다(pacs_db README_DB.md 9절).

> 비밀값(apiKey, 서비스 계정 JSON)은 **절대 저장소에 올리지 마세요.** 환경 변수나 `.streamlit/secrets.toml` 에만 둡니다(둘 다 `.gitignore` 에 있음).

## 0. 키 없이 실행하기 (체험 모드)
`apiKey`·서비스 계정 키가 없어도 같은 화면을 확인할 수 있습니다. 로그인은 가짜, 저장은 메모리(종료하면 사라짐)입니다.
```powershell
streamlit run team_demo.py
```
화면 위에 체험 계정(관리자/검토/등록)이 표시됩니다. 검토 계정으로 `DEMO-001` 을 열면 바로 처리·저장을 체험할 수 있고, `DEMO-002` 는 관리자 배정 흐름을 연습할 수 있습니다.
**연습·시연 대본 점검용이며 Firebase 에 저장되지 않습니다.** 실제 Firebase 연결(`team_main.py`)은 이 저장소에서 검증하지 못했고,
키를 가진 팀원(프로젝트 소유자)이 아래 1~5단계로 확인해야 합니다.

## 1. Firebase 콘솔 (한 번만, 프로젝트 관리자)
1. Authentication → 로그인 방법 → **이메일/비밀번호** 사용 설정
2. Firestore Database 만들기(서울, 프로덕션 모드) → 규칙 탭에 `pacs_db_project/firestore.rules` 내용을 붙여넣고 게시
3. 프로젝트 설정 → 서비스 계정 → **새 비공개 키 생성** → JSON 파일 다운로드 (예: `C:\keys\pacs-key.json`, 저장소 밖에 보관)
4. 프로젝트 설정 → 일반 → 웹 앱의 **apiKey** 복사

## 2. 내 컴퓨터에 설정 (PowerShell)
```powershell
cd pacs-imageproc            # 저장소 루트 (team_main.py 가 있는 폴더)
.venv\Scripts\activate
pip install -r requirements.txt

$env:FIREBASE_API_KEY = "복사한 apiKey"
$env:FIREBASE_SERVICE_ACCOUNT_JSON = Get-Content -Raw C:\keys\pacs-key.json
```
창을 닫으면 사라지므로 새 PowerShell 마다 다시 입력하거나 `.streamlit/secrets.toml` 에 적습니다.
```toml
# .streamlit/secrets.toml  (저장소에 올리지 않음)
FIREBASE_API_KEY = "복사한 apiKey"
FIREBASE_SERVICE_ACCOUNT_JSON = '''{ 서비스 계정 JSON 내용 전체 }'''
```
pacs_db 폴더는 저장소 루트의 `pacs_db_project*` 를 자동으로 찾습니다. 다른 곳에 있으면 `$env:PACS_DB_PATH = "경로"`.

## 3. 첫 관리자와 테스트 계정
1. 앱을 실행하고(`streamlit run team_main.py`) **가입** 탭에서 본인 이메일로 가입합니다(비밀번호 6자 이상). 가입한 사람은 가장 낮은 역할(등록 담당자)입니다.
2. 앱을 끄고 `pacs_db` 폴더에서 관리자 권한을 줍니다.
```powershell
cd pacs_db_project
py -m pacs_db.cli set-role --email 내이메일@gmail.com --role admin
py -m pacs_db.cli seed-demo --password '12자이상비밀번호'      # 역할별 테스트 계정 3개 생성
```

## 4. 케이스와 영상 넣기
`pacs_db_project/README_DB.md` 10절의 `dicom-to-png`/`draft-csv`/`import-cases` 를 사용합니다(PNG/JPEG 만 등록 가능, DICOM 은 변환 필요). 영상 파일은 실행한 컴퓨터의 `data/` 에 저장되므로, **JCloud 에서 영상이 보이려면 JCloud 에서도 같은 import 를 하거나 `data/` 를 복사**해야 합니다.

## 5. 실행과 동작 확인
```powershell
cd ..                         # 저장소 루트
streamlit run team_main.py
```
| 순서 | 계정 | 할 일 | 확인 |
|---|---|---|---|
| 1 | 관리자 | 케이스 선택 → "검토 업무" → 검토 담당자 **배정** | 상태 '배정' |
| 2 | 검토 담당자 | 같은 케이스 → **검토 시작** | 상태 '검토 중' |
| 3 | 검토 담당자 | "영상 도구" → 영상처리 또는 경과 영상 비교 → **저장** | 저장 성공 메시지 |
| 4 | Firebase 콘솔 | Firestore → `cases/{케이스}/runs` | 알고리즘·설정값·ROI·features 가 있는 문서가 생김 |
| 5 | 검토 담당자 | 같은 내용을 다시 저장 | "이미 저장" 처리로 문서가 늘지 않음 |
| 6 | 등록 담당자 | 같은 케이스 열기 | 보이지 않거나(타인 케이스), 안내 문구 후 저장 불가 |

"검토 업무" 영역은 팀 공통 케이스 화면이 생기기 전까지 쓰는 임시 화면입니다.

## 6. JCloud 배포 때
- 환경 변수 `FIREBASE_API_KEY`, `FIREBASE_SERVICE_ACCOUNT_JSON` 을 서버에 설정(파일로 올리지 않음)
- `PACS_DATA_DIR` 를 JCloud 의 영구 저장 경로로 지정
- 실행 명령: `streamlit run team_main.py --server.port <배정 포트> --server.address 0.0.0.0`
- 제출용 테스트 계정은 `seed-demo` 로 만든 계정을 쓰고, 비밀번호가 보고서·화면 녹화·저장소에 노출되지 않게 합니다.

## 7. 문제 해결
| 증상 | 원인과 확인 |
|---|---|
| "FIREBASE_API_KEY 가 설정되지 않았습니다" | 2단계 환경 변수를 같은 PowerShell 창에서 설정했는지 |
| "Firebase 연결에 실패했습니다 (…)" | 서비스 계정 JSON 이 파일 내용 전체인지, Firestore 를 만들었는지 |
| "필요한 패키지가 없습니다" | `pip install -r requirements.txt` |
| "Firebase에서 이메일/비밀번호 로그인을 켜 주세요" | 1단계 1번 |
| "사용 권한이 없는 계정입니다" | `users/{uid}` 문서가 없거나 role 이 잘못됨 → 가입 후 로그인하면 자동 생성, 역할은 3단계 `set-role` |
| 로그인했는데 "볼 수 있는 케이스가 없습니다" | 등록 담당자는 본인 케이스, 검토 담당자는 **배정된** 케이스만 보임 |
| 저장 시 "검토 중 상태에서만…" | 관리자 배정 → 검토 담당자 **검토 시작** 후 저장 |
| 영상이 안 열림 | 그 컴퓨터의 `data/` 에 영상 파일이 있는지(4단계 주의) |
| `pip install` 이 scikit-image 에서 실패 | Python 3.12 (64비트) 가상환경 사용 |

## 8. 이 저장소에서 검증한 것 / 못 한 것
- 검증: 실제 `PacsDB` 를 메모리 저장소로 돌려 로그인(가짜 인증) → 케이스 목록 → 영상 도구 → 저장 → 중복 방지 → 권한 거부 → 임시 업무 흐름(배정·검토·리포트·완료)까지 테스트(`tests/test_pacs_integration.py`).
- **못 한 것:** 실제 Firebase 프로젝트(Authentication 서버, Firestore)에 연결한 실행은 하지 못했습니다. 키가 없어서 이 환경에서는 할 수 없고, 위 5단계 표로 직접 확인해야 합니다.
