"""관리용 명령. 서비스 계정 키가 설정된 컴퓨터에서 한 번씩 실행합니다.

  python -m pacs_db.cli set-role --email 내이메일@gmail.com --role admin
  python -m pacs_db.cli seed-demo --password '12자이상비밀번호'
  python -m pacs_db.cli dicom-to-png --src dicom_폴더 --dst png_폴더
  python -m pacs_db.cli draft-csv --images 이미지_폴더 --csv cases.csv --exam-type XR --limit 20
  python -m pacs_db.cli import-cases --csv cases.csv --images png_폴더
"""
import argparse
from datetime import datetime, timezone

from .config import connect_firestore
from .permissions import ROLES

DEMO_ACCOUNTS = {
    "demo-registrar@example.com": "registrar",
    "demo-reviewer@example.com": "reviewer",
    "demo-admin@example.com": "admin",
}


def _uid_for(email, password=None):
    from firebase_admin import auth
    try:
        return auth.get_user_by_email(email).uid
    except auth.UserNotFoundError:
        if not password:
            raise SystemExit(f"{email} 계정이 없습니다. 먼저 앱에서 회원가입하세요.")
        return auth.create_user(email=email, password=password).uid


def _write_profile(client, uid, email, role):
    ref = client.document(f"users/{uid}")
    if ref.get().exists:
        ref.update({"role": role})
    else:
        ref.set({"role": role, "email": email, "name": "", "created_at":
                 datetime.now(timezone.utc).isoformat(timespec="seconds")})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    role = sub.add_parser("set-role", help="가입한 사용자의 역할을 지정")
    role.add_argument("--email", required=True)
    role.add_argument("--role", required=True, choices=ROLES)
    seed = sub.add_parser("seed-demo", help="역할별 테스트 계정 3개 생성")
    seed.add_argument("--password", required=True, help="테스트 계정 공통 비밀번호(저장소에 적지 마세요)")
    conv = sub.add_parser("dicom-to-png", help="DICOM(.dcm)을 PNG로 변환")
    conv.add_argument("--src", required=True)
    conv.add_argument("--dst", required=True)
    conv.add_argument("--center", type=float, help="윈도우 중심(선택)")
    conv.add_argument("--width", type=float, help="윈도우 폭(선택)")
    conv.add_argument("--max-per-series", type=int, default=5, help="시리즈(폴더)마다 변환할 최대 장수(기본 5, 0이면 전부)")
    conv.add_argument("--draft-csv", help="케이스 목록(cases.csv) 초안을 이 경로에 만듭니다")
    draft = sub.add_parser("draft-csv", help="PNG/JPEG 폴더로 cases.csv 초안 만들기(Kaggle 등)")
    draft.add_argument("--images", required=True)
    draft.add_argument("--csv", required=True)
    draft.add_argument("--exam-type", default="XR", help="CT, MR, XR, US, MG, NM, PT 중 하나")
    draft.add_argument("--exam-date", help="검사일 YYYY-MM-DD (없으면 오늘 날짜)")
    draft.add_argument("--per-case", type=int, default=1, help="케이스 한 건에 묶을 영상 수")
    draft.add_argument("--limit", type=int, default=20, help="전체에서 고르게 고를 영상 수")
    draft.add_argument("--source", default="Kaggle", help="출처(데이터셋 이름)")
    draft.add_argument("--source-url", default="")
    draft.add_argument("--license", default="")
    imp = sub.add_parser("import-cases", help="CSV와 영상 폴더로 케이스·영상 일괄 등록")
    imp.add_argument("--csv", required=True)
    imp.add_argument("--images", required=True)
    imp.add_argument("--as-email", default="demo-registrar@example.com", help="등록자로 쓸 계정")
    imp.add_argument("--data-dir", default="data", help="영상 파일을 저장할 폴더")
    args = parser.parse_args()

    if args.command == "dicom-to-png":
        from .dicom_convert import convert_folder, write_draft_csv
        limit = args.max_per_series or None
        results = convert_folder(args.src, args.dst, args.center, args.width, limit)
        for source, ok, message in results:
            print(("변환 " if ok else "실패 ") + f"{source} -> {message}")
        print(f"합계: {sum(1 for r in results if r[1])}장 변환, {sum(1 for r in results if not r[1])}장 실패")
        if args.draft_csv:
            rows = write_draft_csv(args.src, args.dst, args.draft_csv, limit)
            print(f"{args.draft_csv} 초안 {len(rows)}줄 작성: 출처 주소·라이선스·빈 칸을 직접 채우세요.")
    elif args.command == "draft-csv":
        from .draft import write_draft_from_images
        rows = write_draft_from_images(args.images, args.csv, args.exam_type, args.exam_date, args.per_case,
                                       args.limit, args.source, args.source_url, args.license)
        print(f"{args.csv} 초안 {len(rows)}줄 작성: 출처 주소·라이선스를 확인해서 채우세요.")
    elif args.command == "import-cases":
        from . import build_pacs_db
        from .importer import format_report, import_cases
        db = build_pacs_db(args.data_dir)
        print(format_report(import_cases(db, _uid_for(args.as_email), args.csv, args.images)))
    elif args.command == "set-role":
        client = connect_firestore()
        uid = _uid_for(args.email)
        _write_profile(client, uid, args.email, args.role)
        print(f"{args.email} -> {args.role}")
    else:
        client = connect_firestore()
        for email, user_role in DEMO_ACCOUNTS.items():
            _write_profile(client, _uid_for(email, args.password), email, user_role)
            print(f"{email} -> {user_role}")


if __name__ == "__main__":
    main()
