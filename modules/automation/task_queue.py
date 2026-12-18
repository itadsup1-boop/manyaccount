import threading
import queue
import os
import re
import cv2
from modules.automation.grok_bot import generate_veo_video_batch
from modules.video_core.video_editor import concat_videos
from modules.video_core.post_processing import upload_video_to_drive, save_link_to_sheet
class RenderQueueManager:
    def __init__(self, ui_callback):
        self.job_queue = queue.Queue()
        self.ui_callback = ui_callback
        self.is_running = True
        self.cancel_flag = False
        self.prompts_dir = os.path.abspath("./assets/prompts")
        self.downloads_dir = os.path.abspath("./assets/downloads")
        os.makedirs(self.prompts_dir, exist_ok=True)
        os.makedirs(self.downloads_dir, exist_ok=True)
        self.worker_thread = threading.Thread(target=self.worker, daemon=True)
        self.worker_thread.start()

    def add_job(self, row, video_path, image_path, audio_path, output_name):
        self.cancel_flag = False
        self.job_queue.put({
            'row': row,
            'video_path': video_path,
            'image_path': image_path,
            'audio_path': audio_path,
            'output': output_name
        })

    def stop_all_jobs(self):
        self.cancel_flag = True
        with self.job_queue.mutex:
            self.job_queue.queue.clear()

    def is_cancelled(self):
        return self.cancel_flag

    def stop(self):
        self.is_running = False

    def worker(self):
        while self.is_running:
            try:
                job = self.job_queue.get(timeout=1)
            except queue.Empty:
                continue
            row = job['row']
            video_path = job['video_path']
            image_path = job['image_path']
            output_name = job['output']
            if self.cancel_flag:
                self.job_queue.task_done()
                continue
            base_name = os.path.splitext(os.path.basename(video_path))[0]
            txt_path = os.path.join(self.prompts_dir, f"Prompt_{base_name}.txt")
            if not os.path.exists(txt_path):
                self.ui_callback(row, "LỖI BỎ QUA", f"Chưa có Prompt! Hãy bấm 'Tạo Prompt' ở cột Video trước.")
                self.job_queue.task_done()
                continue

            self.ui_callback(row, "ĐANG ĐỌC PROMPT", f"Đang tải kịch bản từ file Text...")
            try:
                with open(txt_path, 'r', encoding='utf-8') as f:
                    noi_dung = f.read()
                cac_doan = re.split(r'--- CẢNH \d+ ---', noi_dung)
                mang_prompt = [doan.strip() for doan in cac_doan[1:] if doan.strip()]
                if not mang_prompt:
                    self.ui_callback(row, "LỖI", "File Prompt trống hoặc sai định dạng!")
                    self.job_queue.task_done()
                    continue
                self.ui_callback(row, "SẴN SÀNG", f"Có {len(mang_prompt)} cảnh. Đang chuẩn bị môi trường...")
            except Exception as e:
                self.ui_callback(row, "LỖI ĐỌC FILE", str(e))
                self.job_queue.task_done()
                continue

            try:
                def bot_progress(status_title, note):
                    self.ui_callback(row, status_title, note)

                self.ui_callback(row, "TRÍCH XUẤT", "Đang trích xuất frame từ video...")
                cap = cv2.VideoCapture(video_path)
                ret, frame = cap.read()
                cap.release()
                if not ret:
                    raise Exception("Không thể trích xuất frame từ video đầu vào do lỗi đọc video!")
                
                frame_path = os.path.join(self.downloads_dir, f"frame_extract_{row}.png")
                cv2.imwrite(frame_path, frame)

                self.ui_callback(row, "NANO BANANA", "Đang tự động chạy Flow sao chép dáng (Nano Banana)...")
                from modules.automation.web_flow_bot import run_google_labs_flow
                nano_parts = {"nhan_vat": image_path}
                nano_result = run_google_labs_flow(frame_path, nano_parts)

                if nano_result["status"] != "success" or not nano_result.get("files"):
                    raise Exception("Lỗi khi chạy Nano Banana: " + nano_result.get("message", "Tiến trình tạo ảnh thất bại."))
                
                nano_result_files = nano_result.get("files", [])
                nano_image_path = nano_result_files[0]

                # --- BƯỚC CŨ: DỌN DẸP & CHẠY GROK ---
                self.ui_callback(row, "DỌN DẸP", "Đang dọn dẹp file rác...")
                for filename in os.listdir(self.downloads_dir):
                    file_path = os.path.join(self.downloads_dir, filename)
                    try:
                        if os.path.isfile(file_path) and file_path != nano_image_path:
                            # Chỉ xóa nếu là file đang tải dở hoặc file cảnh quay lẻ
                            if filename.endswith(".crdownload") or filename.endswith(".tmp") or "_Canh_" in filename:
                                os.remove(file_path)
                    except Exception:
                        pass

                self.ui_callback(row, "BẮT ĐẦU GROK", "Bắt đầu tiến trình tạo video với Grok...")
                bot_result = generate_veo_video_batch(
                    image_src=nano_image_path,
                    prompts=mang_prompt,
                    base_output_name=output_name,
                    progress_callback=bot_progress,
                    check_cancel_callback=self.is_cancelled
                )

                if not self.cancel_flag and bot_result["status"] == "success":
                    danh_sach_video = bot_result["files"]
                    self.ui_callback(row, "GHÉP FFMPEG", f"Đang ghép nối {len(danh_sach_video)} cảnh thành 1 video duy nhất...")
                    final_video_path = os.path.join(self.downloads_dir, output_name)
                    final_vid = concat_videos(danh_sach_video, final_video_path)

                    self.ui_callback(row, "UPLOAD DRIVE", "Video đã ghép xong. Đang đẩy lên Google Drive...")
                    drive_link = upload_video_to_drive(final_vid, output_name)

                    self.ui_callback(row, "LƯU GOOGLE SHEET", "Đang ghi dữ liệu link vào file Excel Online...")
                    WEB_APP_URL = "https://script.google.com/macros/s/AKfycbyG79Rbumfss17xTX330H1bVtLMcG3I9kc5PtEmxy-bVBl9WEPyUb9TzExa4wFyQhmV/exec"
                    save_link_to_sheet(WEB_APP_URL, output_name, drive_link)

                    self.ui_callback(row, "✅ XONG TOÀN BỘ", f"Đã Up Drive & Lưu Sheet thành công!")

            except Exception as e:
                if str(e) == "USER_CANCEL":
                    self.ui_callback(row, "ĐÃ HỦY KHẨN CẤP", "Tiến trình bị ép buộc dừng lại.")
                elif "credentials.json" in str(e):
                    self.ui_callback(row, "⚠️ XONG NHƯNG CHƯA UP DRIVE", str(e))
                else:
                    self.ui_callback(row, "LỖI HỆ THỐNG", str(e))
            
            # Cleanup temporary files
            try:
                if frame_path and os.path.exists(frame_path):
                    os.remove(frame_path)
                for f in nano_result_files:
                    if os.path.exists(f):
                        os.remove(f)
            except Exception:
                pass

            self.job_queue.task_done()