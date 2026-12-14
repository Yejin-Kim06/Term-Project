"""Firebase Authentication(이메일/비밀번호)을 REST API로 호출합니다.

Streamlit은 서버(파이썬)에서 실행되므로 로그인 확인도 서버에서 합니다.
로그인에 성공하면 Firebase가 돌려주는 uid를 세션에 저장하고,
이후 모든 요청은 이 uid로 users/{uid}의 역할을 다시 읽어 권한을 검사합니다.
"""
import json
import urllib.error
import urllib.request

from .errors import AuthError

URL = "https://identitytoolkit.googleapis.com/v1/accounts:{action}?key={key}"

MESSAGES = {
    "EMAIL_NOT_FOUND": "이메일 또는 비밀번호를 확인해 주세요.",
    "INVALID_PASSWORD": "이메일 또는 비밀번호를 확인해 주세요.",
    "INVALID_LOGIN_CREDENTIALS": "이메일 또는 비밀번호를 확인해 주세요.",
    "INVALID_EMAIL": "이메일 형식을 확인해 주세요.",
    "EMAIL_EXISTS": "가입할 수 없습니다. 기존 계정으로 로그인해 보세요.",
    "OPERATION_NOT_ALLOWED": "Firebase에서 이메일/비밀번호 로그인을 켜 주세요.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "요청이 많습니다. 잠시 뒤 다시 시도해 주세요.",
    "USER_DISABLED": "사용할 수 없는 계정입니다.",
    "CONFIGURATION_NOT_FOUND": "Firebase Authentication을 시작해 주세요.",
}


def _http_post(url, payload):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        return json.loads(error.read() or b"{}")
    except OSError as error:
        raise AuthError("서버에 연결할 수 없습니다. 인터넷 연결을 확인해 주세요.") from error


class AuthClient:
    def __init__(self, api_key, post=None):
        if not api_key:
            raise AuthError("FIREBASE_API_KEY가 설정되지 않았습니다.")
        self.api_key = api_key
        self._post = post or _http_post

    def _call(self, action, email, password):
        body = self._post(URL.format(action=action, key=self.api_key), {
            "email": email, "password": password, "returnSecureToken": True})
        if "error" in body:
            key = str(body["error"].get("message", "")).split(" ")[0]
            raise AuthError(MESSAGES.get(key, f"로그인할 수 없습니다. ({key or 'unknown'})"))
        return {"uid": body["localId"], "email": body.get("email", email)}

    def sign_in(self, email, password):
        return self._call("signInWithPassword", email.strip(), password)

    def sign_up(self, email, password):
        return self._call("signUp", email.strip(), password)
