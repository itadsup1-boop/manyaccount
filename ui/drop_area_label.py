from PyQt6.QtWidgets import QLabel
from PyQt6.QtCore import Qt, pyqtSignal

class DropAreaLabel(QLabel):
    file_dropped = pyqtSignal(str)
    clicked = pyqtSignal()

    def __init__(self, text, file_types):
        super().__init__(text)
        self.file_types = file_types
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("""
            QLabel {
                background-color: #ffffff;
                border: 3px dashed #888;
                border-radius: 15px;
                font-size: 16px;
                color: #333;
                font-weight: bold;
            }
            QLabel:hover {
                border: 3px dashed #28a745;
                background-color: #f0fdf4;
                color: #28a745;
            }
        """)

    def mousePressEvent(self, event):
        self.clicked.emit()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            file_path = event.mimeData().urls()[0].toLocalFile()
            if any(file_path.lower().endswith(ext) for ext in self.file_types):
                event.acceptProposedAction()
                self.setStyleSheet("""
                    QLabel {
                        background-color: #e9f7ef;
                        border: 3px dashed #28a745;
                        border-radius: 15px;
                        font-size: 16px;
                        color: #28a745;
                        font-weight: bold;
                    }
                """)
                return
        event.ignore()

    def dragLeaveEvent(self, event):
        self.setStyleSheet("""
            QLabel {
                background-color: #ffffff;
                border: 3px dashed #888;
                border-radius: 15px;
                font-size: 16px;
                color: #333;
                font-weight: bold;
            }
        """)

    def dropEvent(self, event):
        file_path = event.mimeData().urls()[0].toLocalFile()
        self.file_dropped.emit(file_path)