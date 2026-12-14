
import streamlit as st
from services.firestore_service import get_image_list
from services.storage_service import download_dicom

st.set_page_config(
    page_title="PACS System",
    layout="wide"
)

st.title("PACS 의료영상 시스템")

st.subheader("검사 목록")

# Firestore에서 검사 목록 가져오기
try:
    images = get_image_list()

    if not images:
        st.warning("등록된 검사 데이터가 없습니다.")

    else:
        # 환자 선택
        patient_ids = sorted(set(
            image["patient_id"] for image in images
        ))

        selected_patient = st.selectbox(
            "환자 ID 선택",
            patient_ids
        )

        # 선택한 환자의 검사 목록
        patient_images = [
            image for image in images
            if image["patient_id"] == selected_patient
        ]

        st.write("선택한 환자:", selected_patient)

        for image in patient_images:
            st.divider()

            st.write("파일명:", image["file_name"])
            st.write("검사 종류:", image["exam_type"])
            st.write("Storage 경로:", image["storage_path"])

            if st.button(
                "DICOM 불러오기",
                key=image["document_id"]
            ):
                try:
                    dicom_bytes = download_dicom(
                        image["storage_path"]
                    )

                    st.session_state["dicom_bytes"] = dicom_bytes
                    st.session_state["dicom_file_name"] = image["file_name"]

                    st.success("DICOM 다운로드 성공!")
                    st.write(
                        "파일 크기:",
                        f"{len(dicom_bytes):,} bytes"
                    )

                except Exception as e:
                    st.error(f"DICOM 다운로드 실패: {e}")

except Exception as e:
    st.error(f"데이터 조회 실패: {e}")
