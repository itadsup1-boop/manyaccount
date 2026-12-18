import os
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QWidget,
                             QPushButton, QLabel, QSlider)
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QPixmap
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimediaWidgets import QVideoWidget

class PreviewPopup(QDialog):
    def __init__(self, file_path, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QDialog { background-color: rgba(0, 0, 0, 220); }")

        self.player = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        container = QWidget()
        container.setStyleSheet("background-color: #1e1e1e; border-radius: 10px; border: 1px solid #444;")
        c_layout = QVBoxLayout(container)

        # Header: Nút tắt X
        top_layout = QHBoxLayout()
        top_layout.addStretch()
        btn_close = QPushButton("✖")
        btn_close.setFixedSize(30, 30)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("background-color: #ff4d4f; color: white; border-radius: 15px; font-weight: bold; border: none;")
        btn_close.clicked.connect(self.close_popup)
        top_layout.addWidget(btn_close)
        c_layout.addLayout(top_layout)

        # =========================================================
        # KIỂM TRA ĐỊNH DẠNG FILE
        # =========================================================
        if file_path.lower().endswith(('.png', '.jpg', '.jpeg')):
            # HIỂN THỊ ẢNH
            lbl_content = QLabel()
            lbl_content.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pixmap = QPixmap(file_path)
            if pixmap.width() > 800 or pixmap.height() > 600:
                pixmap = pixmap.scaled(800, 600, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            lbl_content.setPixmap(pixmap)
            c_layout.addWidget(lbl_content)

        elif file_path.lower().endswith(('.mp4', '.avi', '.mov')):
            # HIỂN THỊ TRÌNH PHÁT VIDEO CÓ NÚT TUA
            self.video_widget = QVideoWidget()
            self.video_widget.setMinimumSize(800, 450)

            self.player = QMediaPlayer()
            self.audio_output = QAudioOutput()
            self.player.setAudioOutput(self.audio_output)
            self.player.setVideoOutput(self.video_widget)
            self.player.setSource(QUrl.fromLocalFile(file_path))

            c_layout.addWidget(self.video_widget)

            # --- Thanh điều khiển Player ---
            control_layout = QHBoxLayout()
            control_layout.setContentsMargins(10, 0, 10, 10)

            self.btn_play = QPushButton("⏸") # Mặc định là đang phát nên để icon Tạm dừng
            self.btn_play.setFixedSize(40, 40)
            self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_play.setStyleSheet("color: white; font-size: 20px; background-color: #333; border-radius: 20px; border: none;")
            self.btn_play.clicked.connect(self.toggle_playback)

            self.slider = QSlider(Qt.Orientation.Horizontal)
            self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
            self.slider.setStyleSheet("""
                QSlider::groove:horizontal { height: 6px; background: #444; border-radius: 3px; } 
                QSlider::handle:horizontal { background: #ffc107; width: 14px; margin: -4px 0; border-radius: 7px; }
            """)
            self.slider.sliderMoved.connect(self.set_position)

            control_layout.addWidget(self.btn_play)
            control_layout.addWidget(self.slider)
            c_layout.addLayout(control_layout)

            # Cập nhật thanh slider khi video chạy
            self.player.positionChanged.connect(self.position_changed)
            self.player.durationChanged.connect(self.duration_changed)

            self.player.play()

        else:
            # HIỂN THỊ FILE AUDIO (Tạm thời)
            lbl_content = QLabel(f"🎵 File Audio:\n{os.path.basename(file_path)}")
            lbl_content.setStyleSheet("font-size: 18px; color: white; padding: 50px;")
            lbl_content.setAlignment(Qt.AlignmentFlag.AlignCenter)
            c_layout.addWidget(lbl_content)

        layout.addWidget(container)

    # =========================================================
    # CÁC HÀM ĐIỀU KHIỂN VIDEO
    # =========================================================
    def toggle_playback(self):
        if self.player:
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.player.pause()
                self.btn_play.setText("▶")
            else:
                self.player.play()
                self.btn_play.setText("⏸")

    def position_changed(self, position):
        self.slider.setValue(position)

    def duration_changed(self, duration):
        self.slider.setRange(0, duration)

    def set_position(self, position):
        if self.player:
            self.player.setPosition(position)

    def close_popup(self):
        if self.player:
            self.player.stop()
        self.reject()