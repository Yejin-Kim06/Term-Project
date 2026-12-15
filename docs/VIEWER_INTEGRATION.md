# 이미지 Viewer 팀 앱 통합

## 연결 방식

팀 앱의 `영상 도구` 메뉴에 `이미지 Viewer`를 추가했습니다. Viewer는 현재 케이스에서 가져온 `db.list_images(uid, case_id)` 목록을 표시하고, 선택한 원본은 `db.read_image(uid, case_id, image_id)`로 읽습니다. 별도의 Firestore/Storage 서비스나 DB 컬렉션을 추가하지 않습니다.

## 제공 기능

- DICOM, PNG, JPEG 영상 표시
- Window/Level 중심·폭 조절
- 확대 배율 및 가로·세로 위치 조절
- 화면 설정 초기화
- 같은 케이스 영상 나란히 보기
- 선택형 TorchXRayVision AI 분석

경과 영상 비교와 ROI 영상처리는 기존 팀 앱의 메뉴 및 `PacsDB.add_run()` 저장 경로를 그대로 사용합니다. Viewer 자체는 원본 영상이나 DB 스키마를 변경하지 않습니다.

## 설치

기본 Viewer는 저장소 루트의 `requirements.txt`를 설치하면 됩니다. AI 분석을 사용할 경우에만 추가로 실행합니다.

```bash
pip install -r requirements-ai.txt
```

AI 점수는 교육·참고용이며 의료 진단 결과가 아닙니다. AI 의존성은 용량이 크므로 기본 설치 목록과 분리했습니다.

## 테스트

```bash
pytest -q tests/test_viewer_utils.py
```
