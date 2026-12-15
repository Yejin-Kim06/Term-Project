# 개인 기여 표 (보고서 06 Git 협업·개인별 기여 - 영상처리 파트)

| 성명 | 학번 | GitHub 계정 | 담당 역할 |
|---|---|---|---|
| 김동욱 | 202312601 | (본인 계정 입력) | 영상처리 · 특화 기능(경과 영상 비교) 비교 로직 · 시연 영상 촬영 |

| 구현 내용 | 코드 위치 | Issue / 커밋 / PR | 검증 결과 |
|---|---|---|---|
| 영상 로딩·검증(PNG/JPEG/DICOM) | `imageproc/io.py` | Issue #__ / `git log --grep "feat(io)"` / PR #__ | `tests/test_io.py` 12건 |
| 알고리즘 10종, 설정값 조절 | `imageproc/algorithms.py` | Issue #__ / `feat(algorithms)` / PR #__ | `tests/test_algorithms.py` |
| ROI 선택·통계 | `imageproc/roi.py` | Issue #__ / `feat(roi)` / PR #__ | `tests/test_roi_hist_compare.py` |
| 히스토그램 | `imageproc/histogram.py` | `feat(histogram)` | 동일 |
| 분석 결과 비교 | `imageproc/compare.py`, `scripts/run_experiments.py` | `feat(compare)`, `feat(experiments)` | `results/experiment_summary.md` |
| 리포트·이력 | `imageproc/report.py` | `feat(report)` | `tests/test_report.py` |
| 영상처리 화면 | `app/processing_page.py` | `feat(app)` | `tests/test_app.py` (AppTest 4건) |
| 특화 기능: 경과 영상 비교 | `imageproc/followup.py`, `app/followup_page.py` | `feat(followup)`, `feat(app): 경과 영상 비교` | `tests/test_followup.py` 23건, `tests/test_app.py` 4건 |
| 팀 DB(pacs_db) 연결 | `app/pacs_adapter.py`, `app/team_pages.py` | `feat(integration)`, `test(integration)` | `tests/test_pacs_integration.py` 17건(실제 PacsDB 메모리 저장소) |
| 시연 영상 촬영 | `docs/DEMO_SCRIPT.md` | — | 영상 링크 열람 권한 확인 |

- 코드 작성에 AI(Claude)를 활용했습니다. 커밋 메시지의 `Co-Authored-By` 로 표시했고, 본인이 실행·검증·이해한 내용만 보고서에 기재하세요(아래 "직접 확인할 것").
- 계획한 역할과 실제 역할이 달라졌다면 이유를 여기에 적으세요.

## 직접 확인할 것 (개인 평가는 이해도를 봅니다)
1. `streamlit run app/streamlit_app.py` 로 직접 슬라이더를 움직여 보고, 왜 Median 이 점잡음에 강한지 설명할 수 있는가
2. `pytest -q` 를 직접 실행했는가
3. `docs/ALGORITHMS.md` 의 수치를 `python scripts/run_experiments.py` 로 재현했는가
