# 팀 앱 통합 가이드 (영상처리 파트)

## 호출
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
pytest -q                              # 단위 84 + 화면 시나리오 8
streamlit run app/streamlit_app.py     # 영상처리 화면 단독 확인
```
