"""Firebase 연결 설정. 비밀값은 코드가 아니라 환경 변수나 Streamlit secrets에서 읽습니다."""
import json
import os


def get_setting(name, default=None):
    value = os.environ.get(name)
    if value:
        return value
    try:  # Streamlit 안에서 실행될 때만 secrets를 확인합니다.
        import streamlit as st
        return st.secrets.get(name, default)
    except Exception:
        return default


def connect_firestore():
    """서비스 계정 키로 Firestore 클라이언트를 만듭니다.

    FIREBASE_SERVICE_ACCOUNT_JSON : 키 파일의 JSON 내용 전체(JCloud 환경 변수 권장)
    GOOGLE_APPLICATION_CREDENTIALS: 또는 키 파일 경로
    """
    import firebase_admin
    from firebase_admin import credentials, firestore

    if not firebase_admin._apps:
        raw = get_setting("FIREBASE_SERVICE_ACCOUNT_JSON")
        if raw:
            info = json.loads(raw) if isinstance(raw, str) else dict(raw)
            cred = credentials.Certificate(info)
        else:
            cred = credentials.ApplicationDefault()
        firebase_admin.initialize_app(cred)
    return firestore.client()
