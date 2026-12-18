import os
import time
import shutil
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
                             QLabel, QPushButton, QWidget, QMessageBox, QCheckBox, QScrollArea)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QDragEnterEvent, QDropEvent, QImage
from modules.automation.web_flow_bot import run_google_labs_flow

# ==============================================================
# WIDGET KÉO THẢ: TỰ ĐỘNG CHUYỂN ĐỔI ĐỊNH DẠNG SANG PNG
# ==============================================================
class OutfitDropZone(QLabel):
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.file_path = None # Đường dẫn file cuối cùng (đã convert)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setText(f"+ {title}")
        self.setAcceptDrops(True)
        self.setMinimumSize(100, 80)

        # Thư mục tạm để chứa ảnh đã convert
        self.temp_convert_dir = os.path.abspath("./assets/temp_parts")
        os.makedirs(self.temp_convert_dir, exist_ok=True)

        self.setStyleSheet("""
            QLabel { 
                border: 2px dashed #555; 
                border-radius: 10px; 
                background-color: #252525; 
                color: #888; 
                font-weight: bold; 
                font-size: 13px; 
            }
            QLabel:hover { border-color: #28a745; background-color: #303030; color: #fff; }
        """)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            raw_path = urls[0].toLocalFile()

            print(f"🔄 [PROCESS] Đang xử lý file: {os.path.basename(raw_path)}")

            image = QImage(raw_path)
            if image.isNull():
                QMessageBox.critical(self, "Lỗi", "File này ko phải định dạng ảnh hoặc bị hỏng!")
                return

            # Tạo đường dẫn file PNG mới
            clean_name = f"part_{self.title.replace(' ', '_')}_{int(time.time())}.png"
            converted_path = os.path.join(self.temp_convert_dir, clean_name)

            # Ép lưu thành PNG chất lượng cao nhất
            if image.save(converted_path, "PNG"):
                self.file_path = converted_path
                self.show_preview()
                self.setStyleSheet("border: 2px solid #28a745; border-radius: 10px; background-color: #111;")
                print(f"✅ [SUCCESS] Đã convert sang PNG: {converted_path}")
                event.acceptProposedAction()
            else:
                QMessageBox.critical(self, "Lỗi", "Không thể convert ảnh sang PNG!")

    def show_preview(self):
        if self.file_path:
            pixmap = QPixmap(self.file_path)
            if not pixmap.isNull():
                scaled = pixmap.scaled(self.size() - QSize(10, 10),
                                       Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
                self.setPixmap(scaled)
                self.setText("")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.file_path:
            self.show_preview()

# ==============================================================
# LUỒNG CHẠY NGẦM GỌI BOT
# ==============================================================
class ApiWorker(QThread):
    finished_signal = pyqtSignal(list)
    error_signal = pyqtSignal(str)

    def __init__(self, base_image, parts_data):
        super().__init__()
        self.base_image = base_image
        self.parts_data = parts_data

    def run(self):
        result = run_google_labs_flow(self.base_image, self.parts_data)
        if result["status"] == "success":
            self.finished_signal.emit(result["files"])
        else:
            self.error_signal.emit(result.get("message", "Lỗi không xác định"))

# ==============================================================
# GIAO DIỆN CHÍNH
# ==============================================================
class OutfitEditorPopup(QDialog):
    outfits_generated_signal = pyqtSignal(list)

    def __init__(self, base_image_path, parent=None):
        super().__init__(parent)
        self.base_image_path = base_image_path
        self.is_processing = False
        self.checkboxes = []

        self.setWindowTitle(f"Nano Banana Editor - {os.path.basename(base_image_path)}")
        self.resize(900, 750)
        self.setStyleSheet("background-color: #181818; color: #efefef; font-family: 'Segoe UI', Arial;")

        self.main_layout = QVBoxLayout(self)
        self.setup_ui()

    def setup_ui(self):
        self.editor_container = QWidget()
        grid = QGridLayout(self.editor_container)
        grid.setSpacing(15)

        self.zone_mu = OutfitDropZone("HAT")
        self.zone_ao = OutfitDropZone("TOP")
        self.zone_quan = OutfitDropZone("BOTTOM")
        self.zone_giay = OutfitDropZone("SHOES")
        self.zone_pk_trai = OutfitDropZone("ACC_L")
        self.zone_pk_phai = OutfitDropZone("ACC_R")

        self.zone_mu.setFixedSize(280, 100)
        self.zone_ao.setFixedSize(280, 250)
        self.zone_quan.setFixedSize(280, 180)
        self.zone_giay.setFixedSize(200, 80)
        self.zone_pk_trai.setFixedSize(130, 350)
        self.zone_pk_phai.setFixedSize(130, 350)

        grid.addWidget(self.zone_mu, 0, 1, alignment=Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.zone_pk_trai, 1, 0, alignment=Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.zone_ao, 1, 1, alignment=Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.zone_pk_phai, 1, 2, alignment=Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(self.zone_quan, 2, 1, alignment=Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.zone_giay, 3, 1, alignment=Qt.AlignmentFlag.AlignCenter)

        self.main_layout.addWidget(self.editor_container)

        self.btn_confirm = QPushButton("⚙️ BẮT ĐẦU VẼ TRANG PHỤC (NANO BANANA 2)")
        self.btn_confirm.setFixedHeight(55)
        self.btn_confirm.setStyleSheet("QPushButton { background-color: #0078d4; color: white; font-weight: bold; border-radius: 8px; }")
        self.btn_confirm.clicked.connect(self.process_ai)
        self.main_layout.addWidget(self.btn_confirm)

        self.loading_label = QLabel("⏳ Đang điều khiển Bot quét link Network...\nVui lòng đợi AI vẽ xong!")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_label.setStyleSheet("font-size: 16px; color: #ffaa00; font-weight: bold;")
        self.loading_label.hide()
        self.main_layout.addWidget(self.loading_label)

    def process_ai(self):
        parts = {
            "mu": self.zone_mu.file_path, "ao": self.zone_ao.file_path,
            "quan": self.zone_quan.file_path, "giay": self.zone_giay.file_path,
            "pk_trai": self.zone_pk_trai.file_path, "pk_phai": self.zone_pk_phai.file_path
        }

        valid_parts = {k: v for k, v in parts.items() if v}
        if not valid_parts:
            QMessageBox.warning(self, "Thiếu ảnh", "Chưa kéo ảnh nào vào!")
            return

        self.is_processing = True
        self.editor_container.hide()
        self.btn_confirm.hide()
        self.loading_label.show()

        self.worker = ApiWorker(self.base_image_path, valid_parts)
        self.worker.finished_signal.connect(self.display_results)
        self.worker.error_signal.connect(self.handle_error)
        self.worker.start()

    def display_results(self, images_list):
        self.is_processing = False
        self.loading_label.hide()

        self.result_container = QWidget()
        res_layout = QVBoxLayout(self.result_container)

        title = QLabel("✨ KẾT QUẢ TỪ NANO BANANA:")
        title.setStyleSheet("font-weight: bold; color: #28a745;")
        res_layout.addWidget(title)

        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll_content = QWidget(); scroll_layout = QHBoxLayout(scroll_content)

        self.checkboxes = []
        for path in images_list:
            item = QWidget(); lay = QVBoxLayout(item)
            lbl = QLabel(); pix = QPixmap(path)
            lbl.setPixmap(pix.scaled(300, 450, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            chk = QCheckBox("Lưu ảnh"); chk.setChecked(True)
            lay.addWidget(lbl); lay.addWidget(chk, alignment=Qt.AlignmentFlag.AlignCenter)
            scroll_layout.addWidget(item)
            self.checkboxes.append((chk, path))

        scroll.setWidget(scroll_content); res_layout.addWidget(scroll)
        btn_finish = QPushButton("💾 XÁC NHẬN LƯU VÀO CỘT")
        btn_finish.setFixedHeight(50); btn_finish.clicked.connect(self.finalize_save)
        res_layout.addWidget(btn_finish)
        self.main_layout.addWidget(self.result_container)

    def finalize_save(self):
        final_list = []
        for chk, path in self.checkboxes:
            if chk.isChecked(): final_list.append(path)
            else:
                try: os.remove(path)
                except: pass

        # Dọn dẹp folder temp sau khi xong việc
        temp_dir = os.path.abspath("./assets/temp_parts")
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)

        if final_list:
            self.outfits_generated_signal.emit(final_list)
        self.accept()

    def handle_error(self, msg):
        self.is_processing = False
        QMessageBox.critical(self, "Lỗi Hệ Thống", f"Bot gặp lỗi: {msg}")
        self.close()