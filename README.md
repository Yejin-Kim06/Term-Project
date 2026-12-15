# 교육용 웹 PACS - 영상처리 모듈

초급프로젝트 PBL Term Project. 이 저장소의 `imageproc/` 는 **영상처리 담당 파트**입니다.

| 기능 | 위치 |
|---|---|
| 영상 로딩(PNG/JPEG/DICOM) · 오류 검출 | `imageproc/io.py` |
| 알고리즘 10종 + 설정값 조절 | `imageproc/algorithms.py` |
| ROI 선택 · 통계 | `imageproc/roi.py` |
| 히스토그램 | `imageproc/histogram.py` |
| 결과 비교(지표/파라미터 스윕) | `imageproc/compare.py` |
| 처리 이력 · 리포트(MD/HTML/JSON) | `imageproc/report.py` |
| 경과 영상 비교(특화 기능) | `imageproc/followup.py`, `app/followup_page.py` |
| 팀 DB(pacs_db) 연결 | `app/pacs_adapter.py`, `app/team_pages.py` |
| Firebase 연결 실행 앱 | `team_main.py`, `app/team_app.py` (설정: `docs/FIREBASE_SETUP.md`), 키 없이 실행하는 체험 모드 `team_demo.py` |
| Streamlit 화면 | `app/` |

## 실행
```bash
pip install -r requirements.txt
python scripts/make_samples.py        # 합성 샘플(모의 케이스) 생성
streamlit run app/streamlit_app.py
pytest -q
```

## 문서
- `docs/ALGORITHMS.md` 알고리즘 설명·실험 결과·한계 (보고서 03장 초안)
- `docs/FIREBASE_SETUP.md` Firebase 연결·실행·동작 확인·문제 해결
- `docs/INTEGRATION.md` 팀 앱 통합과 Firestore 이력 스키마
- `docs/FOLLOWUP.md` 특화 기능(경과 영상 비교) 설계·검증·한계 (보고서 04장 초안)
- `docs/DEMO_SCRIPT.md` 시연 영상 촬영 대본
- `docs/ISSUES_AND_PRS.md`, `docs/CONTRIBUTION.md` Issue/PR 초안과 개인 기여 표
- `results/` 비교 실험 산출물 (`python scripts/run_experiments.py` 로 재현)

교육용 모의 케이스 결과이며 실제 진단이나 임상 성능을 입증하지 않습니다.
