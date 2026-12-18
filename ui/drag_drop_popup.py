from PyQt6.QtWidgets import QDialog, QVBoxLayout, QFileDialog, QPushButton
from PyQt6.QtCore import Qt, pyqtSignal

from ui.drop_area_label import DropAreaLabel

class DragDropPopup(QDialog):
    file_selected = pyqtSignal(str)

    def __init__(self, drop_text, file_types, dialog_filter, parent=None):
        super().__init__(parent)
        self.dialog_filter = dialog_filter

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.setStyleSheet("QDialog { background-color: rgba(0, 0, 0, 180); }")

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.drop_label = DropAreaLabel(f"{drop_text}\n\n(Hoặc Click vào đây để chọn file)", file_types)
        self.drop_label.setFixedSize(550, 320)
        self.drop_label.file_dropped.connect(self.on_file_selected)
        self.drop_label.clicked.connect(self.open_file_dialog)

        self.btn_close = QPushButton("✖", self.drop_label)
        self.btn_close.setFixedSize(30, 30)
        self.btn_close.move(510, 10)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #ff4d4f;
                color: white;
                border: none;
                border-radius: 15px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #ff7875;
            }
        """)
        self.btn_close.clicked.connect(self.reject)

        layout.addWidget(self.drop_label)

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn File", "", self.dialog_filter)
        if path:
            self.on_file_selected(path)

    def on_file_selected(self, path):
        self.file_selected.emit(path)
        self.accept()

    # Đã xóa bỏ hoàn toàn hàm mousePressEvent cũ gây lỗi click ra ngoài.
    # Bây giờ người dùng sẽ dùng nút X để tắt một cách chủ động!