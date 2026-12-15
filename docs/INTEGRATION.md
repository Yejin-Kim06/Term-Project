# 팀 앱 통합 가이드 (영상처리 파트)

## 가장 쉬운 방법: 팀 DB(`pacs_db`)와 연결된 화면 (권장)

`PacsDB` 의 `read_image / add_run / list_runs` 에 맞춰 연결해 두었습니다. 로그인·케이스 선택 이후 화면에서 한 줄만 부르면 됩니다.

```python
from app.team_pages import render_case_image_tools

db = build_pacs_db("data")                       # pacs_db README_DB.md 5절과 같음
render_case_image_tools(db, uid, case_id)        # uid = 로그인한 사용자, case_id = 선택한 케이스
```

| 기능 | 동작 |
|---|---|
| 영상 선택 | `db.list_images` 목록에서 고르고 `db.read_image` 로 원본을 읽음 (원본은 수정하지 않음) |
| 영상처리 · ROI 분석 | 처리 후 "처리 결과 이력 저장" → `db.add_run`(알고리즘 key, 설정값, ROI, 전후 통계·지표, 결과 PNG) |
| 경과 영상 비교 | 시점 A/B 선택 → `db.add_run`(알고리즘 `followup_compare`, **이후 영상 B** 에 붙여 저장, A 영상 id 는 params 에 기록) |
| 이전 설정 불러오기 | `db.list_runs` 기록 중 이 모듈이 저장한 것만 골라 알고리즘·설정값·ROI 복원 |
| 중복 저장 | 내용(영상·설정·ROI·결과 해시·메모)에서 `request_id` 를 계산해 같은 내용은 1건만 저장 |
| 권한 | 배정된 검토 담당자 + '검토 중' 상태에서만 저장(PacsDB 규칙 그대로). 그 외에는 화면에 안내하고, 저장 시도는 오류로 표시되며 기록이 남지 않음 |

저장되는 run 문서 (`cases/{case}/runs/{runId}`)
```
algorithm   "clahe" | "gaussian" | ... | "followup_compare"
params      {"clip_limit": 2.0, "tile_grid": 8}                                  (경과 비교는 처리 설정·정렬·A/B 영상 id)
roi         {"x":136,"y":86,"w":68,"h":68} | null
features    {"kind": "processing"|"followup_compare", stats_before/after, metrics, delta, notes, ...}
result_path 결과 영상 PNG (경과 비교는 A|B|차이 비교 이미지)
```
모든 값은 JSON 호환(numpy·inf·NaN 없음, 배열 안의 배열 없음)이라 Firestore 에 그대로 들어갑니다.

### 연결할 때 확인할 것
- 저장소 루트를 Python 경로에 둡니다(`app`, `imageproc` 패키지를 import 하기 위해). 팀의 `app.py`(최상위 파일)가 같은 폴더에 있으면 이름이 `app/` 패키지와 겹치니, 팀 앱 진입 파일 이름을 바꾸거나 다른 폴더에 두세요.
- `requirements.txt` 를 합칩니다: 이 저장소의 numpy, opencv-python-headless, scikit-image, matplotlib, pandas(streamlit 이 설치), 그리고 DB 쪽 firebase-admin.
- 영상은 `db.add_image` 가 PNG/JPEG 만 받으므로 DICOM 은 `pacs_db` 의 `dicom-to-png` 변환 후 들어옵니다. 변환 시 윈도잉으로 정보 손실이 있어 처리 결과 해석에 한계가 있습니다.
- 테스트: `PACS_DB_PATH="pacs_db 패키지가 있는 폴더" pytest -q` (실제 `PacsDB` 를 메모리 저장소로 사용, 경로가 없으면 이 테스트만 건너뜀).

---

## 직접 호출하는 방법 (DB 없이/다른 저장소를 쓸 때)

### 영상처리 화면
```python
from app.processing_page import render_processing_page
render_processing_page(
    user=st.session_state["user_email"],          # Firebase Authentication 로그인 사용자 (필수, 빈 값이면 기록 생성 거부)
    case_id=selected_case_id,                       # 선택
    image=(image_bytes, filename),                  # 케이스 영상(Storage/JCloud 에서 읽은 바이트). None 이면 업로드/샘플 선택 UI
    save_record=save_processing_record,             # dict 1건을 Cloud Firestore 에 쓰는 팀 공통 함수. 예외 발생 시 화면에 실패 표시, 이력 미등록
)
```
권한 검사(검토 담당자만 처리 가능 등)는 **호출하는 쪽(팀 공통 코드)** 에서 한 뒤 이 함수를 호출하세요. 이 모듈은 Firebase 에 접근하지 않습니다.

## 경과 영상 비교 호출 (특화 기능)
```python
from app.followup_page import render_followup_page
render_followup_page(
    user=st.session_state["user_email"], case_id=selected_case_id,
    images=((bytes_a, filename_a, "2026-10-01"), (bytes_b, filename_b, "2026-11-01")),  # 같은 케이스의 시점 영상 2개 (이전, 이후)
    previous_records=records_for_case,   # 선택: 이 케이스의 이전 처리/비교 기록 dict 리스트 (이전 설정 불러오기에 사용)
    save_record=save_followup_record,    # dict 1건 저장 (kind="followup_compare")
)
```
시점 영상의 등록·조회·선택 화면은 케이스·DB 담당 영역입니다. 이 화면은 선택된 두 영상 바이트만 받습니다.
저장 문서는 `FollowupRecord.to_firestore_dict()` 이며 `kind="followup_compare"`, `image_a/image_b`(sha256, filename, label),
`algorithm, params, roi, align, stats_a, stats_b, delta, metrics, area_a, area_b, change_fraction` 등을 가집니다.

## Firestore `processing_history/{record_id}` 문서 (`ProcessingRecord.to_firestore_dict()`)
| 필드 | 예 |
|---|---|
| record_id / case_id | uuid hex / "CASE-001" |
| image_sha256 / image_filename | 원본 바이트 해시 / 파일명 |
| algorithm / algorithm_label / algorithm_version | "clahe" / "CLAHE (…)" / "imageproc-0.1.0" |
| params | {"clip_limit": 2.0, "tile_grid": 8} |
| roi | {"x":148,"y":98,"w":44,"h":44} 또는 null(전체) |
| stats_before / stats_after | mean, std, variance, min, max, median, area_px, roi |
| metrics | mse, psnr_db(동일 영상이면 null), ssim, 엔트로피, 선명도 등 |
| extras | Otsu 임계값 등 |
| result_sha256 | 처리 결과 배열 해시(결과 파일 저장 후 대조용) |
| created_by / created_at(UTC ISO) / notes | 실행자 / 시각 / 검토 메모 |

- 영상 바이트는 문서에 넣지 않습니다. 결과 영상을 저장하려면 `apply_algorithm(...).image` 를 PNG 로 인코딩해 Storage 에 올리고 경로를 팀 스키마에 맞춰 추가하세요.
- 서비스 계정 키·비밀번호는 저장소에 넣지 않습니다(`.gitignore` 반영).

## 실행·테스트
```bash
pip install -r requirements.txt
python scripts/make_samples.py && python scripts/run_experiments.py
pytest -q                              # 영상처리 92건 (pacs_db 연결 테스트 17건은 PACS_DB_PATH 가 있을 때 추가 실행)
streamlit run app/streamlit_app.py     # 영상처리 화면 단독 확인
```
