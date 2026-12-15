# Issue / PR 초안 (GitHub에 직접 등록하세요)

과제 안내문 8쪽: 본인 계정으로 Issue → 브랜치·커밋 → PR → **다른 팀원의 코드리뷰 후 병합**. 아래는 이 저장소의 브랜치와 대응하는 초안입니다.
등록 후 번호를 `docs/CONTRIBUTION.md` 표에 채우세요.

| # | Issue 제목 | 담당 | 완료 조건 | 브랜치 |
|---|---|---|---|---|
| 1 | 영상 로딩과 오류 검증 | 본인 | PNG/JPEG/DICOM 읽기, 미지원·손상 파일 사유 안내, 원본 불변 | `feature/image-io` |
| 2 | 영상처리 알고리즘 10종 + 설정값 검증 | 본인 | 4개 목적 분류, 범위 밖 설정값 거부 | `feature/algorithms` |
| 3 | ROI 선택·통계와 히스토그램 | 본인 | 평균·표준편차·분산 등, 범위 밖 ROI 거부, 전/후 히스토그램 | `feature/roi-stats` |
| 4 | 결과 비교(지표·설정값 스윕) | 본인 | 같은 원본·ROI 기준 비교표 | `feature/compare` |
| 5 | 처리 이력·리포트 생성 | 본인 | Firestore 문서 dict, MD/HTML 리포트 | `feature/report` |
| 6 | 합성 샘플·비교 실험 | 본인 | 조건별 실험 결과 CSV/그림 | `feature/samples-experiments` |
| 7 | Streamlit 영상처리 화면 | 본인 | 설정값 슬라이더, ROI, 비교, 이력 저장 | `feature/streamlit-processing-page` |
| 8 | 경과 영상 비교(특화 기능) | 본인 | 두 시점을 같은 ROI·설정으로 비교, 이전 설정 불러오기, 비교 기록 | `feature/followup-core`, `feature/followup-page` |
| 9 | 팀 앱 통합(권한·Firestore 저장 연결) | 본인 + DB 담당 | `render_processing_page` 호출, 저장 콜백 연결 | (통합 시 생성) |

## PR 본문 템플릿
```
## 목적
(예: 영상처리 알고리즘 10종과 설정값 검증을 추가합니다. Closes #2)

## 변경 내용
- imageproc/algorithms.py: 알고리즘 레지스트리, ParamSpec 검증
- tests/test_algorithms.py: 전체 알고리즘 실행, 잘못된 설정값 사유 검증

## 테스트 결과
pytest -q  →  전체 통과

## 리뷰 요청
- 파라미터 범위(예: Canny low<high)가 합리적인지
- 한계(점 세부 약화)를 화면에서 충분히 안내하는지
```
## 리뷰어가 볼 항목(팀원에게 전달)
- 원본 배열을 수정하는 코드가 없는가 (`apply_algorithm` 은 복사 후 처리)
- 사용자 입력이 HTML에 그대로 들어가지 않는가 (`report.py` 에서 이스케이프)
- 저장 실패 시 기록이 남지 않는가 (`processing_page.py` 의 try/except)
