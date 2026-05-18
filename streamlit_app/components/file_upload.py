"""
File upload component for uploading CSV files
"""
import streamlit as st
import asyncio
from typing import List
from streamlit_app.config import MAX_FILES, MAX_FILE_SIZE_BYTES
from streamlit_app.utils.validators import validate_file
from streamlit_app.utils.api_client import APIClient
from streamlit_app.utils.session_state import (
    get_user_credentials,
    add_uploaded_file,
    get_uploaded_files,
    add_chat_message,
    is_processing,
)
from streamlit_app.components.preview_modal import render_preview_modal


def render_file_upload_widget() -> None:
    """
    Render the file upload widget in the sidebar
    """
    st.sidebar.markdown("### 📤 Upload Files")

    # Show current uploaded files count
    uploaded_files = get_uploaded_files()
    remaining_slots = MAX_FILES - len(uploaded_files)

    st.sidebar.markdown(f"**Files uploaded:** {len(uploaded_files)}/{MAX_FILES}")

    if len(uploaded_files) > 0:
        st.sidebar.markdown("**Uploaded files:**")

        for file_info in uploaded_files:
            # Use a container for each file with columns
            with st.sidebar:
                col1, col2 = st.columns([4, 1])
                with col1:
                    st.markdown(
                        f"✅ {file_info.get('filename')} ({file_info.get('size_mb', 0):.2f} MB)"
                    )
                with col2:
                    processing = is_processing()
                    help_text = "Preview data"
                    if processing:
                        help_text = "Preview disabled while agent is thinking..."
                        
                    if st.button(
                        "👁",
                        key=f"preview_{file_info.get('file_id')}",
                        help=help_text,
                        use_container_width=True,
                        disabled=processing,
                    ):
                        # Directly call the dialog function - @st.dialog handles showing the modal
                        # without needing st.rerun() which would interrupt ongoing operations
                        st.session_state.preview_file_id = file_info.get("file_id")
                        st.session_state.preview_filename = file_info.get("filename")
                        render_preview_modal()

    # File uploader
    if remaining_slots > 0:
        uploaded_file_list = st.sidebar.file_uploader(
            f"Choose CSV files (max {MAX_FILES})",
            type=["csv"],
            accept_multiple_files=True,
            key="file_uploader",
            help=f"Upload up to {remaining_slots} more CSV file(s), max 100MB each",
        )

        # Process uploaded files
        if uploaded_file_list and len(uploaded_file_list) > 0:
            if len(uploaded_file_list) > remaining_slots:
                st.sidebar.error(
                    f"⚠️ You can only upload {remaining_slots} more file(s)"
                )
                return

            # Track if any files were successfully uploaded
            any_uploaded = False

            # Process each file
            for uploaded_file in uploaded_file_list:
                # Check if already uploaded
                existing_files = [f.get("filename") for f in uploaded_files]
                if uploaded_file.name in existing_files:
                    st.sidebar.info(f"✓ {uploaded_file.name} already uploaded")
                    continue

                # Validate file
                file_size = uploaded_file.size
                is_valid, error_msg = validate_file(uploaded_file.name, file_size)

                if not is_valid:
                    st.sidebar.error(f"❌ {uploaded_file.name}: {error_msg}")
                    continue

                # Upload the file
                with st.sidebar.status(
                    f"Uploading {uploaded_file.name}...", expanded=True
                ) as status:
                    success = asyncio.run(upload_file(uploaded_file))

                    if success:
                        status.update(
                            label=f"✅ {uploaded_file.name} uploaded successfully!",
                            state="complete",
                        )
                        any_uploaded = True
                    else:
                        status.update(
                            label=f"❌ Failed to upload {uploaded_file.name}",
                            state="error",
                        )

            # Only rerun if new files were uploaded
            if any_uploaded:
                st.rerun()




async def upload_file(uploaded_file) -> bool:
    """
    Upload a single file through the backend API

    Args:
        uploaded_file: Streamlit UploadedFile object

    Returns:
        True if upload successful, False otherwise
    """
    try:
        api_client = APIClient()
        user_context = get_user_credentials()

        # Step 1: Initiate upload and get presigned URL
        st.write("📋 Initiating upload...")
        init_response, error = await api_client.initiate_file_upload(
            filename=uploaded_file.name, user_context=user_context
        )

        if error or not init_response:
            st.error(f"Failed to initiate upload: {error}")
            add_chat_message(
                "assistant", f"❌ Failed to initiate upload for {uploaded_file.name}: {error}"
            )
            return False

        file_id = init_response.get("file_id")
        presigned_url = init_response.get("url")
        url_fields = init_response.get("url_fields", {})

        st.write(f"📝 File ID: {file_id[:8]}...")

        # Step 2: Upload to S3
        st.write("☁️ Uploading to S3...")
        file_bytes = uploaded_file.read()

        success, s3_error = await api_client.upload_to_s3(
            presigned_url=presigned_url,
            url_fields=url_fields,
            file_data=file_bytes,
            filename=uploaded_file.name
        )

        if not success:
            st.error(f"S3 upload failed: {s3_error}")
            add_chat_message(
                "assistant", f"❌ S3 upload failed for {uploaded_file.name}: {s3_error}"
            )
            return False

        st.write("✅ S3 upload complete")

        # Step 3: Complete upload on backend
        st.write("🔄 Finalizing upload...")
        complete_response, complete_error = await api_client.complete_file_upload(
            file_id=file_id, user_context=user_context
        )

        if complete_error or not complete_response:
            st.error(f"Failed to complete upload: {complete_error}")
            add_chat_message(
                "assistant",
                f"❌ Failed to complete upload for {uploaded_file.name}: {complete_error}",
            )
            return False

        # Store file info in session state
        file_info = {
            "file_id": file_id,
            "filename": uploaded_file.name,
            "size_mb": uploaded_file.size / (1024 * 1024),
            "status": complete_response.get("data", {}).get("status", "uploaded"),
        }
        add_uploaded_file(file_info)

        st.write("✅ Upload finalized")

        # Add success message to chat
        add_chat_message(
            "assistant",
            f"✅ **File uploaded successfully!**\n\n"
            f"- **Filename:** {uploaded_file.name}\n"
            f"- **File ID:** `{file_id}`\n"
            f"- **Size:** {file_info['size_mb']:.2f} MB\n"
            f"- **Status:** {file_info['status']}",
        )

        return True

    except Exception as e:
        st.error(f"Error during upload: {str(e)}")
        add_chat_message(
            "assistant", f"❌ Error uploading {uploaded_file.name}: {str(e)}"
        )
        return False
