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
| Streamlit 화면 | `app/` |

## 실행
```bash
pip install -r requirements.txt
python scripts/make_samples.py        # 합성 샘플(모의 케이스) 생성
streamlit run app/streamlit_app.py
pytest -q
```
