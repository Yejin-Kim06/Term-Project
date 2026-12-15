"""실행 진입 파일 (Firebase 연결).   streamlit run team_main.py

필요한 설정(환경 변수 또는 .streamlit/secrets.toml, 저장소에는 올리지 않음):
  FIREBASE_API_KEY               Firebase 콘솔 > 프로젝트 설정 > 일반 > 웹 앱 apiKey
  FIREBASE_SERVICE_ACCOUNT_JSON  서비스 계정 키 JSON 파일의 내용 전체 (또는 GOOGLE_APPLICATION_CREDENTIALS=키 파일 경로)
선택:
  PACS_DATA_DIR                  영상 파일 저장 폴더(기본 data/, JCloud 영구 저장 경로로 지정)
  PACS_DB_PATH                   pacs_db 패키지가 들어 있는 폴더(기본: 저장소 루트의 pacs_db_project* 폴더 자동 탐색)
"""
import glob
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))                       # app / imageproc 패키지
_cands = [os.environ.get("PACS_DB_PATH", "")] + sorted(glob.glob(str(ROOT / "pacs_db_project*"))) + [str(ROOT)]
_db_path = next((c for c in _cands if c and (pathlib.Path(c) / "pacs_db" / "__init__.py").exists()), None)
if _db_path:
    sys.path.append(_db_path)                       # append: 팀의 app.py 가 app 패키지를 가리지 않게 함

import streamlit as st  # noqa: E402

st.set_page_config(page_title="교육용 웹 PACS", layout="wide")

if _db_path is None:
    st.error("pacs_db 폴더를 찾을 수 없습니다. 저장소 루트에 pacs_db_project 폴더가 있는지, 또는 PACS_DB_PATH 를 확인하세요.")
    st.stop()

from pacs_db import AuthClient, AuthError, PacsError, build_pacs_db, get_setting  # noqa: E402

from app.team_app import run_app  # noqa: E402


@st.cache_resource(show_spinner="Firebase 에 연결하는 중...")
def _connect(data_dir: str):
    return build_pacs_db(data_dir)


try:
    api_key = get_setting("FIREBASE_API_KEY")
    if not api_key:
        raise AuthError("FIREBASE_API_KEY 가 설정되지 않았습니다. docs/FIREBASE_SETUP.md 의 3단계를 확인하세요.")
    auth = AuthClient(api_key)
    db = _connect(os.environ.get("PACS_DATA_DIR", "data"))
except (AuthError, PacsError) as e:
    st.error(str(e))
    st.stop()
except ModuleNotFoundError as e:
    st.error(f"필요한 패키지가 없습니다 ({e.name}). `pip install -r requirements.txt` 를 실행하세요.")
    st.stop()
except Exception as e:  # 키 JSON 형식 오류, 네트워크 오류 등. 비밀값이 메시지에 섞이지 않도록 종류만 보여준다.
    st.error(f"Firebase 연결에 실패했습니다 ({type(e).__name__}). FIREBASE_SERVICE_ACCOUNT_JSON 값과 Firestore 사용 설정을 확인하세요.")
    st.stop()

run_app(db, auth)
