import streamlit as st
import os
import io
import re
import tempfile
import subprocess
from PIL import Image

# Thử nạp các thư viện của Google Drive. 
# Nếu người dùng chưa cài đặt trong requirements.txt, cơ chế này giúp tránh làm sập ứng dụng khi GDRIVE_ENABLED = False.
try:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseUpload
    GDRIVE_IMPORTS_OK = True
except ImportError:
    GDRIVE_IMPORTS_OK = False

### --- KHAI BÁO BẬT/TẮT TÍNH NĂNG GOOGLE DRIVE ---
### BẠN CÓ THỂ ĐỔI GIÁ TRỊ NÀY THÀNH True KHI ĐÃ SẴN SÀNG KÍCH HOẠT LẠI TÍNH NĂNG UPLOAD GOOGLE DRIVE
GDRIVE_ENABLED = False

### --- HẰNG SỐ & ĐỊNH CẤU HÌNH ---
### ID thư mục mẹ trên Google Drive (Mọi thư mục con như 109, 110 sẽ được tạo ở đây)
def get_gdrive_parent_folder_id():
    try:
        return st.secrets.get("gdrive", {}).get("parent_folder_id", "YOUR_GOOGLE_DRIVE_PARENT_FOLDER_ID")
    except Exception:
        return "YOUR_GOOGLE_DRIVE_PARENT_FOLDER_ID"

def _escape_drive_query_value(value):
    return str(value).replace("\\", "\\\\").replace("'", "\\'")

### --- HÀM KHỞI TẠO GOOGLE DRIVE SERVICE ---
@st.cache_resource
def get_gdrive_service():
    """Khởi tạo Drive API Service sử dụng Google Service Account từ Secrets"""
    if not GDRIVE_IMPORTS_OK:
        st.error("❌ Không thể khởi chạy Google Drive API do thiếu thư viện. Vui lòng thêm `google-api-python-client` và `google-auth` vào file requirements.txt!")
        return None
    try:
        gcp_info = st.secrets["gcp_service_account"]
        creds = service_account.Credentials.from_service_account_info(
            gcp_info, scopes=["https://www.googleapis.com/auth/drive"]
        )
        service = build("drive", "v3", credentials=creds)
        return service
    except Exception as e:
        st.error(f"❌ Không thể cấu hình Google Drive API. Vui lòng kiểm tra st.secrets. Lỗi: {e}")
        return None

### --- CÁC HÀM XỬ LÝ GOOGLE DRIVE ---
def find_or_create_folder(service, folder_name, parent_id):
    """Tìm thư mục con bằng tên dưới thư mục mẹ. Nếu chưa có thì tạo mới."""
    folder_name = str(folder_name).strip()
    if not folder_name:
        st.error("❌ Tên thư mục không được để trống.")
        return None
    safe_name = _escape_drive_query_value(folder_name)
    safe_parent = _escape_drive_query_value(parent_id)
    query = f"name = '{safe_name}' and '{safe_parent}' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    try:
        results = service.files().list(q=query, fields="files(id, name)").execute()
        items = results.get("files", [])
        if items:
            return items[0]['id']
        else:
            file_metadata = {
                'name': folder_name,
                'mimeType': 'application/vnd.google-apps.folder',
                'parents': [parent_id]
            }
            folder = service.files().create(body=file_metadata, fields='id').execute()
            return folder.get('id')
    except Exception as e:
        st.error(f"❌ Lỗi khi tìm hoặc tạo thư mục: {e}")
        return None

def upload_file_to_drive(service, file_bytes, filename, mime_type, folder_id):
    """Upload file từ bộ nhớ lên thư mục chỉ định trên Google Drive"""
    file_metadata = {
        "name": filename,
        "parents": [folder_id]
    }
    media = MediaIoBaseUpload(io.BytesIO(file_bytes), mimetype=mime_type, resumable=True)
    try:
        file = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id, name, webViewLink"
        ).execute()
        return file
    except Exception as e:
        st.error(f"❌ Lỗi khi upload file lên Drive: {e}")
        return None

### --- CÁC HÀM NÉN HÌNH ẢNH & VIDEO (TỐI ƯU DISK-BASED TRÁNH SẬP RAM) ---
def compress_image(image_bytes, file_ext, target_size_mb=20.0):
    """Giảm chất lượng hình ảnh về dưới mức dung lượng mục tiêu (20MB).
    Trả về (bytes, success, output_ext, output_mime).
    """
    target_size_bytes = target_size_mb * 1024 * 1024
    if len(image_bytes) <= target_size_bytes:
        return image_bytes, False, file_ext, None
        
    try:
        # Ghi file tạm ra ổ đĩa thay vì xử lý hoàn toàn trên RAM để bảo vệ 1GB RAM của Streamlit
        with tempfile.TemporaryDirectory() as temp_dir:
            safe_ext = file_ext if re.match(r'^\.[a-z0-9]+$', file_ext) else ".img"
            input_path = os.path.join(temp_dir, f"temp_input{safe_ext}")
            with open(input_path, "wb") as f:
                f.write(image_bytes)
            
            with Image.open(input_path) as img:
                if img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                
                quality = 90
                output_path = os.path.join(temp_dir, "temp_output.jpg")
                img.save(output_path, "JPEG", quality=quality)
                
                while os.path.getsize(output_path) > target_size_bytes and quality > 10:
                    quality -= 10
                    img.save(output_path, "JPEG", quality=quality)
                
                if os.path.getsize(output_path) > target_size_bytes:
                    return image_bytes, False, file_ext, None
                
                with open(output_path, "rb") as f:
                    compressed_bytes = f.read()
                
                return compressed_bytes, True, ".jpg", "image/jpeg"
    except Exception as e:
        st.error(f"❌ Lỗi khi nén ảnh: {e}")
        return image_bytes, False, file_ext, None

def get_video_duration(input_path):
    """Sử dụng ffprobe để lấy thời lượng video phục vụ tính toán bitrate"""
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", input_path
    ]
    try:
        output = subprocess.check_output(cmd).decode().strip()
        return float(output)
    except Exception:
        return None

def compress_video(video_bytes, file_ext=".mp4", target_size_mb=20.0):
    """Nén video về dưới 20MB bằng cách tự động tính toán bitrate và dùng ffmpeg.
    Trả về (bytes, success, output_ext, output_mime).
    """
    target_size_bytes = target_size_mb * 1024 * 1024
    if len(video_bytes) <= target_size_bytes:
        return video_bytes, False, file_ext, None
        
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            safe_ext = file_ext if re.match(r'^\.[a-z0-9]+$', file_ext) else ".mp4"
            input_path = os.path.join(temp_dir, f"temp_input{safe_ext}")
            output_path = os.path.join(temp_dir, "temp_output.mp4")
            
            with open(input_path, "wb") as f:
                f.write(video_bytes)
                
            duration = get_video_duration(input_path)
            if not duration or duration <= 0:
                return video_bytes, False, file_ext, None
                
            # Tính tổng bitrate mục tiêu (trừ hao 15% container overhead) rồi trừ bitrate audio
            total_bitrate_kbps = int((target_size_bytes * 8) / (duration * 1000) * 0.85)
            audio_bitrate_kbps = 128 if total_bitrate_kbps > 384 else 64
            target_bitrate_kbps = total_bitrate_kbps - audio_bitrate_kbps
            if target_bitrate_kbps <= 0:
                return video_bytes, False, file_ext, None
            
            # Chạy ffmpeg
            cmd = [
                "ffmpeg", "-y", "-i", input_path,
                "-b:v", f"{target_bitrate_kbps}k",
                "-maxrate", f"{target_bitrate_kbps}k",
                "-bufsize", f"{max(target_bitrate_kbps // 2, 1)}k",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-profile:v", "baseline", "-level", "3.0",
                "-c:a", "aac", "-b:a", f"{audio_bitrate_kbps}k",
                output_path
            ]
            
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
            if (
                result.returncode == 0
                and os.path.exists(output_path)
                and 0 < os.path.getsize(output_path) <= target_size_bytes
            ):
                with open(output_path, "rb") as f:
                    compressed_bytes = f.read()
                return compressed_bytes, True, ".mp4", "video/mp4"
            
        return video_bytes, False, file_ext, None
    except Exception as e:
        st.error(f"❌ Lỗi khi nén video: {e}")
        return video_bytes, False, file_ext, None

### --- HÀM CHÍNH SHOW GIAO DIỆN CHUYỂN TỪ APP CHÍNH ---
def show_attachment_center():
    st.markdown(
        """
        <style>
        #MainMenu {visibility: hidden;}
        .stButton>button {
            width: 100%;
        }
        </style>
        """,
        unsafe_allow_html=True
    )
    
    st.title("📁 Attachment Center (v5)")
    st.markdown("Tool tối ưu dung lượng attachment để gửi Discord hoặc upload trực tiếp lên Google Drive.")
    st.markdown("---")
    
    # Khởi tạo service chỉ khi GDRIVE_ENABLED bật
    service = None
    if GDRIVE_ENABLED:
        if GDRIVE_IMPORTS_OK:
            service = get_gdrive_service()
        else:
            st.error("❌ Không thể nạp thư viện Google Drive. Vui lòng thêm `google-api-python-client` và `google-auth` vào requirements.txt!")
            
    st.subheader("📤 Upload Attachment & Lựa chọn chức năng")
    uploaded_file = st.file_uploader(
        "Kéo thả hoặc chọn file hình ảnh/video của bạn",
        type=["png", "jpg", "jpeg", "mp4", "mov", "avi", "mkv"]
    )
    
    if uploaded_file is not None:
        file_bytes = uploaded_file.getvalue()
        file_name = uploaded_file.name
        file_size_mb = len(file_bytes) / (1024 * 1024)
        mime_type = uploaded_file.type
        file_ext = os.path.splitext(file_name)[1].lower()
        file_signature = (file_name, len(file_bytes))
        
        # Khởi tạo session state để lưu trạng thái file đã xử lý
        if "processed_file" not in st.session_state or st.session_state.get("original_signature") != file_signature:
            st.session_state.processed_file = None
            st.session_state.is_compressed = False
            st.session_state.original_name = file_name
            st.session_state.original_signature = file_signature
            st.session_state.processed_ext = file_ext
            st.session_state.processed_mime = mime_type
            st.session_state.compression_ratio = 0.0
            st.session_state.show_upload_form = False
            
        # Hiển thị thông số file gốc
        st.info(f"📁 **File đã chọn:** {file_name} | ⚖️ **Dung lượng:** {file_size_mb:.2f} MB")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.caption("🚀 Giảm dung lượng file xuống dưới 20MB để gửi Discord.")
            if st.button("⚡ Compress (Nén file)", type="primary"):
                if file_size_mb <= 20.0:
                    st.success("✅ File gốc đã dưới 20MB! Sẵn sàng tải về hoặc upload thẳng lên Drive.")
                    st.session_state.processed_file = file_bytes
                    st.session_state.is_compressed = False
                    st.session_state.processed_ext = file_ext
                    st.session_state.processed_mime = mime_type
                else:
                    with st.spinner("🔄 Đang xử lý nén file dưới 20MB..."):
                        if file_ext in [".png", ".jpg", ".jpeg"]:
                            compressed_bytes, ok, out_ext, out_mime = compress_image(file_bytes, file_ext)
                        elif file_ext in [".mp4", ".mov", ".avi", ".mkv"]:
                            compressed_bytes, ok, out_ext, out_mime = compress_video(file_bytes, file_ext=file_ext)
                        else:
                            compressed_bytes, ok, out_ext, out_mime = file_bytes, False, file_ext, mime_type
                            
                        if ok:
                            final_size_mb = len(compressed_bytes) / (1024 * 1024)
                            ratio = (1 - (len(compressed_bytes) / len(file_bytes))) * 100
                            st.session_state.processed_file = compressed_bytes
                            st.session_state.is_compressed = True
                            st.session_state.processed_ext = out_ext or file_ext
                            st.session_state.processed_mime = out_mime or mime_type
                            st.session_state.compression_ratio = ratio
                            
                            st.success(f"🎉 Nén thành công! Dung lượng mới: **{final_size_mb:.2f} MB** (Giảm **{ratio:.1f}%**)")
                            if ratio >= 90.0:
                                st.warning("⚠️ Cảnh báo: Chất lượng file đã bị giảm sâu (>90%) để đạt mức dung lượng dưới 20MB.")
                        else:
                            st.error("❌ Không thể nén file về dưới 20MB. Vui lòng kiểm tra lại định dạng hoặc độ dài.")
                            
            # Nếu đã có file được xử lý, hiển thị nút tải về
            if st.session_state.processed_file is not None:
                out_filename = file_name
                out_mime = mime_type
                if st.session_state.is_compressed:
                    name_part, _ = os.path.splitext(file_name)
                    out_ext = st.session_state.get("processed_ext", file_ext)
                    out_filename = f"{name_part}_compressed{out_ext}"
                    out_mime = st.session_state.get("processed_mime", mime_type)
                    
                st.download_button(
                    label="📥 Tải file tạm thời",
                    data=st.session_state.processed_file,
                    file_name=out_filename,
                    mime=out_mime
                )
                
        with col2:
            # Nút Upload Google Drive
            st.caption("⏳ Tính năng upload Google Drive đang tạm tắt.")
            upload_disabled = not GDRIVE_ENABLED
            upload_label = "☁️ Upload Google Drive"
            if upload_disabled:
                upload_label += " [Tạm tắt]"
                
            if st.button(upload_label, type="secondary", disabled=upload_disabled):
                st.session_state.show_upload_form = True
                
        # Hiển thị Form cấu hình upload khi click vào Upload
        if GDRIVE_ENABLED and st.session_state.get("show_upload_form", False):
            st.markdown("---")
            st.subheader("📝 Cấu hình thư mục & Tên file trên Drive")
            
            default_folder = "Chung"
            default_save_name = file_name
            
            match = re.match(r"^([a-zA-Z0-9]+)[-_](.+)$", file_name)
            if match:
                default_folder = match.group(1)
                default_save_name = match.group(2)
            
            if st.session_state.processed_file is not None and st.session_state.is_compressed:
                name_part, _ = os.path.splitext(default_save_name)
                out_ext = st.session_state.get("processed_ext", file_ext)
                if "_compressed" not in name_part:
                    default_save_name = f"{name_part}_compressed{out_ext}"
            
            with st.form("gdrive_upload_form"):
                target_folder = st.text_input("📁 Tên thư mục lưu trữ (Ví dụ: 055, 109):", value=default_folder)
                save_name = st.text_input("📄 Tên file sẽ lưu trên Drive:", value=default_save_name)
                
                submit_upload = st.form_submit_button("🚀 Xác nhận tải lên Drive")
                
                if submit_upload:
                    if not service:
                        st.error("❌ Google Drive Service chưa được khởi tạo. Vui lòng cấu hình st.secrets.")
                    else:
                        with st.spinner("📤 Đang tải file lên Google Drive..."):
                            upload_bytes = st.session_state.processed_file if st.session_state.processed_file is not None else file_bytes
                            upload_mime = st.session_state.get("processed_mime", mime_type) if st.session_state.processed_file is not None else mime_type
                            
                            folder_id = find_or_create_folder(service, target_folder, get_gdrive_parent_folder_id())
                            if folder_id:
                                uploaded_gfile = upload_file_to_drive(service, upload_bytes, save_name, upload_mime, folder_id)
                                if uploaded_gfile:
                                    st.success(f"🎉 Tải lên thành công! File ID: `{uploaded_gfile.get('id')}`")
                                    st.markdown(f"🔗 **Đường dẫn truy cập:** [{uploaded_gfile.get('webViewLink')}]({uploaded_gfile.get('webViewLink')})")
                                    st.session_state.show_upload_form = False
                                else:
                                    st.error("❌ Tải lên thất bại. Vui lòng kiểm tra lại file hoặc quyền truy cập.")
                            else:
                                st.error("❌ Không thể xác định thư mục lưu trữ.")
                                
        if GDRIVE_ENABLED and service is None:
            st.info("💡 Vui lòng cấu hình `gcp_service_account` và `gdrive.parent_folder_id` trong `st.secrets`.")
