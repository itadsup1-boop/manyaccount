import os
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QPlainTextEdit, QLabel, QWidget, QMessageBox
from PyQt6.QtCore import Qt

class PromptEditorPopup(QDialog):
    def __init__(self, file_path, parent=None): # Đổi txt_path thành file_path cho khớp với ui_main
        super().__init__(parent)
        self.file_path = file_path

        # Giao diện không viền, nền trong suốt cực sang
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Container chính
        container = QWidget()
        container.setStyleSheet("background-color: #1e1e1e; border-radius: 12px; border: 1px solid #444;")
        container.setFixedSize(750, 550)
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(20, 20, 20, 20)
        c_layout.setSpacing(15)

        # Header: Tiêu đề + Nút đóng
        header_layout = QHBoxLayout()
        title_name = os.path.basename(self.file_path)
        title = QLabel(f"📝 CHỈNH SỬA PROMPT: {title_name}")
        title.setStyleSheet("color: #ffaa00; font-weight: bold; font-size: 15px; border: none;")

        btn_close = QPushButton("✖")
        btn_close.setFixedSize(30, 30)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("""
            QPushButton { background-color: #333; color: white; border-radius: 15px; font-weight: bold; border: none; }
            QPushButton:hover { background-color: #ff4d4f; }
        """)
        btn_close.clicked.connect(self.reject)

        header_layout.addWidget(title)
        header_layout.addStretch()
        header_layout.addWidget(btn_close)
        c_layout.addLayout(header_layout)

        # Trình chỉnh sửa văn bản
        self.text_editor = QPlainTextEdit()
        self.text_editor.setPlaceholderText("Nhập nội dung prompt phân tích chuyển động tại đây...")
        self.text_editor.setStyleSheet("""
            QPlainTextEdit {
                background-color: #121212; 
                color: #e0e0e0; 
                border: 1px solid #333; 
                border-radius: 8px; 
                padding: 15px; 
                font-size: 14px;
                font-family: 'Consolas', 'Courier New';
            }
        """)
        c_layout.addWidget(self.text_editor)

        # Load nội dung file (Nếu chưa có file thì để trống)
        if os.path.exists(self.file_path):
            try:
                with open(self.file_path, 'r', encoding='utf-8') as f:
                    self.text_editor.setPlainText(f.read())
            except Exception as e:
                print(f"Lỗi đọc file: {e}")

        # Nút Lưu
        btn_save = QPushButton("💾 XÁC NHẬN LƯU PROMPT")
        btn_save.setMinimumHeight(50)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton { 
                background-color: #28a745; color: white; font-weight: bold; 
                border-radius: 8px; font-size: 14px; border: none;
            }
            QPushButton:hover { background-color: #218838; transform: scale(1.02); }
        """)
        btn_save.clicked.connect(self.save_prompt)
        c_layout.addWidget(btn_save)

        layout.addWidget(container)

    def save_prompt(self):
        content = self.text_editor.toPlainText().strip()
        if not content:
            QMessageBox.warning(self, "Cảnh báo", "Prompt không được để trống!")
            return

        try:
            # Tự động tạo thư mục nếu chưa có
            os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
            with open(self.file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Lỗi", f"Không thể lưu file: {str(e)}")

    # Thêm hiệu ứng kéo cửa sổ (vì đã ẩn frame)
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            diff = event.globalPosition().toPoint() - self._drag_pos
            self.move(self.pos() + diff)
            self._drag_pos = event.globalPosition().toPoint()