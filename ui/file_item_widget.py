import os
import cv2
from contextlib import contextmanager
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel,
                             QPushButton, QCheckBox, QMessageBox)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage

from ui.preview_popup import PreviewPopup
from ui.prompt_editor_popup import PromptEditorPopup

@contextmanager
def silence_c_warnings():
    import sys
    try:
        fd = sys.stderr.fileno()
        devnull = os.open(os.devnull, os.O_WRONLY)
        old_stderr = os.dup(fd)
        os.dup2(devnull, fd)
        is_redirected = True
    except Exception:
        is_redirected = False
    try:
        yield
    finally:
        if is_redirected:
            os.dup2(old_stderr, fd)
            os.close(devnull)
            os.close(old_stderr)

class FileItemWidget(QWidget):
    generate_prompt_signal = pyqtSignal(str, object)
    check_toggled_signal = pyqtSignal(str, bool)
    delete_item_signal = pyqtSignal(object)
    edit_outfit_signal = pyqtSignal(str)
    def __init__(self, file_path, is_video_col=False, selection_mode="multi"):
        super().__init__()
        self.file_path = file_path
        self.is_video_col = is_video_col

        layout = QHBoxLayout()
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(10)

        self.checkbox = QCheckBox()
        self.checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.checkbox.setFixedSize(24, 24)

        if selection_mode == "single":
            self.checkbox.setStyleSheet("""
                QCheckBox { background: transparent; }
                QCheckBox::indicator { width: 18px; height: 18px; border-radius: 9px; border: 2px solid #555; background-color: #222; }
                QCheckBox::indicator:checked { background-color: #007bff; border: 2px solid #007bff; }
            """)
        else:
            self.checkbox.setStyleSheet("""
                QCheckBox { background: transparent; }
                QCheckBox::indicator { width: 18px; height: 18px; border-radius: 3px; border: 2px solid #555; background-color: #222; }
                QCheckBox::indicator:checked { background-color: #28a745; border: 2px solid #28a745; }
            """)

        self.checkbox.toggled.connect(lambda checked: self.check_toggled_signal.emit(self.file_path, checked))
        layout.addWidget(self.checkbox, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(60, 60)
        self.thumb_label.setStyleSheet("border: 1px solid #444; border-radius: 5px; background-color: #000; color: white;")
        self.thumb_label.setScaledContents(True)
        self.thumb_label.setCursor(Qt.CursorShape.PointingHandCursor)

        if file_path.lower().endswith(('.png', '.jpg', '.jpeg')):
            self.thumb_label.setPixmap(QPixmap(file_path))
        elif file_path.lower().endswith(('.mp4', '.avi', '.mov')):
            pixmap = self.get_video_thumbnail(file_path)
            if pixmap:
                self.thumb_label.setPixmap(pixmap)
            else:
                self.thumb_label.setText("🎬")
                self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            self.thumb_label.setText("🎵")
            self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.thumb_label.mousePressEvent = self.show_preview
        layout.addWidget(self.thumb_label, alignment=Qt.AlignmentFlag.AlignVCenter)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(4)
        info_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        base_name = os.path.basename(file_path)
        max_len = 20

        if len(base_name) > max_len:
            name_part, ext = os.path.splitext(base_name)
            keep_len = max_len - len(ext) - 3
            if keep_len > 0:
                display_name = name_part[:keep_len] + "..." + ext
            else:
                display_name = base_name[:max_len-3] + "..."
        else:
            display_name = base_name

        self.name_label = QLabel(display_name)
        self.name_label.setToolTip(base_name) # Tooltip hiện tên gốc khi hover chuột
        self.name_label.setStyleSheet("font-size: 13px; font-weight: bold; color: white;")
        info_layout.addWidget(self.name_label)
        # =========================================================

        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(5)

        if is_video_col:
            self.btn_prompt = QPushButton("✨ Tạo Prompt")
            self.btn_prompt.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_prompt.setStyleSheet("QPushButton { background-color: #ffc107; color: #000; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;} QPushButton:hover { background-color: #e0a800; }")
            self.btn_prompt.clicked.connect(lambda: self.generate_prompt_signal.emit(self.file_path, self))

            self.btn_edit = QPushButton("✏️ Sửa")
            self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_edit.setStyleSheet("QPushButton { background-color: #17a2b8; color: white; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;} QPushButton:hover { background-color: #138496; }")
            self.btn_edit.clicked.connect(self.edit_prompt)

            btn_layout.addWidget(self.btn_prompt)
            btn_layout.addWidget(self.btn_edit)
            self.check_prompt_exists()
        else:
            if self.file_path.lower().endswith(('.png', '.jpg', '.jpeg')):
                self.btn_outfit = QPushButton("👕 Chỉnh sửa")
                self.btn_outfit.setCursor(Qt.CursorShape.PointingHandCursor)
                self.btn_outfit.setStyleSheet("QPushButton { background-color: #6f42c1; color: white; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;} QPushButton:hover { background-color: #59339d; }")
                self.btn_outfit.clicked.connect(lambda: self.edit_outfit_signal.emit(self.file_path))
                btn_layout.addWidget(self.btn_outfit)
        self.btn_delete = QPushButton("🗑️ Xóa")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setStyleSheet("QPushButton { background-color: #dc3545; color: white; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;} QPushButton:hover { background-color: #c82333; }")
        self.btn_delete.clicked.connect(self.delete_item)

        btn_layout.addWidget(self.btn_delete)
        btn_layout.addStretch()

        info_layout.addLayout(btn_layout)
        layout.addLayout(info_layout)
        layout.addStretch()

        self.setLayout(layout)

    def check_prompt_exists(self):
        base_name = os.path.splitext(os.path.basename(self.file_path))[0]
        txt_path = os.path.abspath(f"./assets/prompts/Prompt_{base_name}.txt")
        if os.path.exists(txt_path):
            self.btn_edit.setVisible(True)
            self.btn_prompt.setText("✨ Tạo lại")
        else:
            self.btn_edit.setVisible(False)

    def edit_prompt(self):
        base_name = os.path.splitext(os.path.basename(self.file_path))[0]
        txt_path = os.path.abspath(f"./assets/prompts/Prompt_{base_name}.txt")
        if os.path.exists(txt_path):
            popup = PromptEditorPopup(txt_path, self.window())
            popup.exec()

    def delete_item(self):
        reply = QMessageBox.question(
            self, 'Xác nhận xóa',
            f"Bạn có chắc chắn muốn xóa file này khỏi máy tính?\n\n{os.path.basename(self.file_path)}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                if os.path.exists(self.file_path):
                    os.remove(self.file_path)
            except Exception as e:
                print(f"Lỗi xóa file gốc: {e}")

            if self.is_video_col:
                base_name = os.path.splitext(os.path.basename(self.file_path))[0]
                txt_path = os.path.abspath(f"./assets/prompts/Prompt_{base_name}.txt")
                try:
                    if os.path.exists(txt_path):
                        os.remove(txt_path)
                except Exception as e:
                    print(f"Lỗi xóa file prompt: {e}")

            self.delete_item_signal.emit(self)
            self.setParent(None)
            self.deleteLater()

    def get_video_thumbnail(self, path):
        try:
            with silence_c_warnings():
                cap = cv2.VideoCapture(path)
                ret, frame = cap.read()
                cap.release()
            if ret:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w, ch = frame.shape
                bytes_per_line = ch * w
                qt_image = QImage(frame.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
                return QPixmap.fromImage(qt_image)
        except Exception:
            pass
        return None

    def show_preview(self, event):
        popup = PreviewPopup(self.file_path, self.window())
        popup.exec()