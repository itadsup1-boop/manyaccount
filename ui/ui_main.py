import os
import time
import threading
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
                             QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox, QFrame, QLabel)
from PyQt6.QtCore import pyqtSignal, Qt
from ui.file_column_widget import FileColumnWidget

from ui.outfit_editor_popup import OutfitEditorPopup

class VeoAppUI(QWidget):
    update_status_signal = pyqtSignal(int, str, str)

    def __init__(self, queue_manager=None):
        super().__init__()
        self.queue_manager = queue_manager
        self.init_ui()
        self.update_status_signal.connect(self.update_table_row)

    def create_separator(self):
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet("background-color: rgba(255, 255, 255, 0.3);")
        return line

    def truncate_name(self, name, max_len=30):
        if len(name) > max_len:
            name_part, ext = os.path.splitext(name)
            keep_len = max_len - len(ext) - 3
            if keep_len > 0:
                return name_part[:keep_len] + "..." + ext
            return name[:max_len-3] + "..."
        return name

    def init_ui(self):
        self.setWindowTitle("Veo Auto - Pro UI")
        self.resize(1050, 750) # Tăng nhẹ chiều cao
        self.setStyleSheet("QWidget { background-color: #222; color: white; } QTableWidget { background-color: #121212; color: white; gridline-color: #444; } QHeaderView::section { background-color: #333; color: white; border: 1px solid #444; }")

        main_layout = QVBoxLayout(self)
        columns_layout = QHBoxLayout()

        self.col_image = FileColumnWidget("Ảnh Nhân Vật", "📸 KÉO THẢ ẢNH", ['.jpg', '.jpeg', '.png'], "Image Files (*.jpg *.png *.jpeg)", subfolder="images", is_video_col=False, selection_mode="single")
        self.col_video = FileColumnWidget("Video (Lấy Prompt)", "🎬 KÉO THẢ VIDEO", ['.mp4', '.avi', '.mov'], "Video Files (*.mp4 *.avi *.mov)", subfolder="videos", is_video_col=True, selection_mode="multi")
        self.col_audio = FileColumnWidget("Voice Lồng Tiếng", "🎙️ KÉO THẢ VOICE", ['.mp3', '.wav', '.m4a'], "Audio Files (*.mp3 *.wav *.m4a)", subfolder="audios", is_video_col=False, selection_mode="single")

        columns_layout.addWidget(self.col_image)
        columns_layout.addWidget(self.create_separator())
        columns_layout.addWidget(self.col_video)
        columns_layout.addWidget(self.create_separator())
        columns_layout.addWidget(self.col_audio)

        main_layout.addLayout(columns_layout)

        # =================================================================
        # THÊM NÚT SỬA PROMPT CHUYỂN ĐỘNG (MÀU CAM)
        # =================================================================
        prompt_action_layout = QHBoxLayout()
        self.btn_edit_motion = QPushButton("📝 Sửa Prompt Phân Tích Chuyển Động (Grok)")
        self.btn_edit_motion.setFixedHeight(42)
        self.btn_edit_motion.setFixedWidth(450)
        self.btn_edit_motion.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit_motion.setStyleSheet("""
            QPushButton { 
                background-color: #d88100; color: white; border-radius: 6px; 
                font-weight: bold; font-size: 13px; border: 1px solid #b36b00;
            }
            QPushButton:hover { background-color: #f39c12; }
        """)
        self.btn_edit_motion.clicked.connect(self.open_motion_prompt_editor)
        prompt_action_layout.addWidget(self.btn_edit_motion, alignment=Qt.AlignmentFlag.AlignCenter)
        main_layout.addLayout(prompt_action_layout)

        # Hàng nút điều khiển chính
        btn_layout = QHBoxLayout()
        self.btn_chrome_grok = QPushButton("🌐 QUẢN LÝ GROK")
        self.btn_chrome_grok.setMinimumHeight(45)
        self.btn_chrome_grok.setStyleSheet("QPushButton { background-color: #007bff; color: white; border-radius: 5px; font-weight: bold; border: none; }")
        self.btn_chrome_grok.clicked.connect(self.open_grok_manager)

        self.btn_chrome_nano = QPushButton("🌐 QUẢN LÝ NANO BANANA")
        self.btn_chrome_nano.setMinimumHeight(45)
        self.btn_chrome_nano.setStyleSheet("QPushButton { background-color: #17a2b8; color: white; border-radius: 5px; font-weight: bold; border: none; }")
        self.btn_chrome_nano.clicked.connect(self.open_nano_manager)

        self.btn_generate = QPushButton("🚀 THÊM HÀNG ĐỢI RENDER")
        self.btn_generate.setMinimumHeight(45)
        self.btn_generate.setStyleSheet("QPushButton { background-color: #28a745; color: white; border-radius: 5px; font-weight: bold; border: none; }")
        self.btn_generate.clicked.connect(self.submit_job)

        self.btn_stop = QPushButton("🛑 DỪNG KHẨN CẤP")
        self.btn_stop.setMinimumHeight(45); self.btn_stop.setFixedWidth(160)
        self.btn_stop.setStyleSheet("QPushButton { background-color: #dc3545; color: white; border-radius: 5px; font-weight: bold; border: none; }")
        self.btn_stop.clicked.connect(self.stop_all)

        btn_layout.addWidget(self.btn_chrome_grok)
        btn_layout.addWidget(self.btn_chrome_nano)
        btn_layout.addWidget(self.btn_generate)
        btn_layout.addWidget(self.btn_stop)
        main_layout.addLayout(btn_layout)

        # Bảng trạng thái
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Nguồn Dữ Liệu / Output", "Trạng Thái", "Ghi Chú & File"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        main_layout.addWidget(self.table)

    def open_motion_prompt_editor(self):
        import os
        from ui.prompt_editor_popup import PromptEditorPopup
        file_path = os.path.abspath("./assets/prompts/motion_analysis.txt")
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        try:
            self.motion_editor = PromptEditorPopup(file_path=file_path, parent=self)
            self.motion_editor.exec()
        except Exception as e:
            QMessageBox.critical(self, "Lỗi", f"Không mở được Editor: {e}")

    def open_grok_manager(self):
        def run_browser():
            import undetected_chromedriver as uc
            user_data_dir = os.path.abspath("./assets/grok")
            os.makedirs(user_data_dir, exist_ok=True)
            options = uc.ChromeOptions()
            options.add_argument(f"--user-data-dir={user_data_dir}")
            options.add_argument('--no-first-run')
            options.add_argument('--no-service-autorun')
            options.add_argument('--password-store=basic')
            options.add_argument('--profile-directory=Default')
            try:
                driver = uc.Chrome(options=options, use_subprocess=True)
                driver.get("https://grok.com/")
                while len(driver.window_handles) > 0: time.sleep(1)
            except: pass
            finally:
                try: driver.quit()
                except: pass
        QMessageBox.information(self, "Mở Chrome", "Bấm OK để mở Chrome đăng nhập GROK. Sau khi đăng nhập và chạy ổn, hãy tắt thanh cửa sổ trình duyệt.")
        threading.Thread(target=run_browser, daemon=True).start()

    def open_nano_manager(self):
        def run_browser():
            from playwright.sync_api import sync_playwright
            user_data_dir = os.path.abspath("./assets/nano_banana")
            os.makedirs(user_data_dir, exist_ok=True)
            with sync_playwright() as p:
                try:
                    browser_context = p.chromium.launch_persistent_context(
                        user_data_dir=user_data_dir,
                        channel="chrome",
                        headless=False,
                        args=[
                            '--no-sandbox',
                            '--disable-setuid-sandbox',
                            '--disable-blink-features=AutomationControlled',
                            '--profile-directory=Default',
                            '--password-store=basic'
                        ],
                        viewport={'width': 1280, 'height': 720}
                    )
                    page = browser_context.pages[0] if browser_context.pages else browser_context.new_page()
                    page.goto("https://labs.google/fx/tools/flow")
                    
                    # Giữ trình duyệt mở cho tới khi người dùng đóng thủ công hoặc tắt app
                    while len(browser_context.pages) > 0:
                        time.sleep(1)
                except Exception as e:
                    print(f"Lỗi Playwright Manager: {e}")
                finally:
                    try: browser_context.close()
                    except: pass
        QMessageBox.information(self, "Mở Chrome", "Bấm OK để mở trình duyệt Google Chrome (Playwright) đăng nhập NANO BANANA.\nVui lòng đăng nhập vào Google, sau đó TẮT CỬA SỔ trình duyệt để lưu Session.")
        threading.Thread(target=run_browser, daemon=True).start()

    def submit_job(self):
        selected_images = self.col_image.get_selected_files()
        selected_videos = self.col_video.get_selected_files()
        selected_audios = self.col_audio.get_selected_files()

        if not selected_images or not selected_videos:
            QMessageBox.warning(self, "Lỗi", "Chọn đủ Ảnh và Video!")
            return

        img_path = selected_images[0]
        aud_path = selected_audios[0] if selected_audios else ""

        for vid_path in selected_videos:
            row = self.table.rowCount()
            vid_name = os.path.basename(vid_path)
            img_name = os.path.basename(img_path)
            output_name = f"Output_{os.path.splitext(img_name)[0]}_{os.path.splitext(vid_name)[0]}.mp4"

            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(f"📸 {img_name}\n🎬 {vid_name}"))
            self.table.setItem(row, 1, QTableWidgetItem("ĐANG CHỜ..."))
            self.table.setItem(row, 2, QTableWidgetItem("Đang lấy Prompt từ file text..."))

            if self.queue_manager:
                self.queue_manager.add_job(row, vid_path, img_path, aud_path, output_name)

    def stop_all(self):
        if self.queue_manager: self.queue_manager.stop_all_jobs()
        QMessageBox.information(self, "Dừng", "Đã gửi lệnh dừng tất cả!")

    def update_table_row(self, row, status, note):
        self.table.setItem(row, 1, QTableWidgetItem(status))
        
        if status == "✅ XONG TOÀN BỘ" and note.startswith("["):
            try:
                output_name = note[1:note.index("]")]
                clean_note = note[note.index("]")+1:].strip()
                
                self.table.setItem(row, 2, QTableWidgetItem(clean_note))
                
                self.replace_col0_with_video_btn(row, output_name)
                return
            except ValueError:
                pass 
                
        self.table.setItem(row, 2, QTableWidgetItem(note))

    def replace_col0_with_video_btn(self, row, output_name):
        video_path = os.path.abspath(f"./assets/downloads/{output_name}")
        
        # Tạo nút bấm nổi bật hơn
        btn_play = QPushButton(f"▶️ XEM VIDEO TRÊN APP")
        btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_play.setStyleSheet("""
            QPushButton { 
                background-color: #e83e8c; color: white; font-weight: bold; 
                border-radius: 5px; padding: 15px 10px; font-size: 13px; border: none;
            }
            QPushButton:hover { background-color: #d81b60; }
        """)

        # Định nghĩa hàm gọi Popup Preview của mày
        def show_video_preview():
            import os
            from ui.preview_popup import PreviewPopup
            from PyQt6.QtWidgets import QMessageBox
            
            if os.path.exists(video_path):
                print(f"🎬 [HỆ THỐNG] Đang mở trình phát cho: {output_name}")
                popup = PreviewPopup(video_path, self.window())
                popup.exec()
            else:
                QMessageBox.warning(self, "Lỗi", "Không tìm thấy file video trên ổ cứng!")

        btn_play.clicked.connect(show_video_preview)
        
        self.table.setCellWidget(row, 0, btn_play)

    def open_outfit_editor(self):
        selected = self.col_image.get_selected_files()
        if not selected:
            QMessageBox.warning(self, "Lỗi", "Vui lòng tích chọn 1 ảnh nhân vật để sửa đồ!")
            return
        try:
            self.editor = OutfitEditorPopup(selected[0], self)
            self.editor.outfits_generated_signal.connect(self.add_new_outfits_to_column)
            self.editor.exec()
        except Exception as e:
            QMessageBox.critical(self, "Lỗi", f"Không mở được Editor Nano Banana: {e}")

    def add_new_outfits_to_column(self, new_images_list):
        if not new_images_list:
            return

        print(f"📥 [HỆ THỐNG] Đang nạp {len(new_images_list)} ảnh mới vào danh sách...")

        for img_path in new_images_list:
            if os.path.exists(img_path):
                self.col_image.load_files()

        QMessageBox.information(self, "Thành công", "Đã thêm ảnh mới vào danh sách.\nBây giờ mày có thể tích chọn chúng để chạy Grok!")