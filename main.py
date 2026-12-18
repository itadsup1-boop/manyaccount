import sys
import os

os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
os.environ["FFMPEG_LOG_LEVEL"] = "quiet"
os.environ["OPENCV_VIDEOIO_DEBUG"] = "0"

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import qInstallMessageHandler, QtMsgType
from ui.ui_main import VeoAppUI
from modules.automation.task_queue import RenderQueueManager

def qt_message_handler(mode, context, message):
    blacklisted_keywords = [
        "Unknown cover type",
        "Input #0",
        "Metadata",
        "Duration:",
        "Stream #",
        "avc1"
    ]
    if any(keyword in message for keyword in blacklisted_keywords):
        return
    if mode in (QtMsgType.QtFatalMsg, QtMsgType.QtCriticalMsg):
        print(message)

def main():
    qInstallMessageHandler(qt_message_handler)

    os.makedirs("assets/downloads", exist_ok=True)
    os.makedirs("assets/chrome_profile_uc", exist_ok=True)
    os.makedirs("assets/prompts", exist_ok=True)
    os.makedirs("assets/inputs", exist_ok=True)

    app = QApplication(sys.argv)
    window = VeoAppUI(None)

    def update_ui_status(row, status, note):
        print(f"[{status}] Dòng {row + 1} - {note}")
        window.update_status_signal.emit(row, status, note)

    queue_manager = RenderQueueManager(ui_callback=update_ui_status)
    window.queue_manager = queue_manager

    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()