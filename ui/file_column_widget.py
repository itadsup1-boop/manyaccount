import os
import shutil
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QPushButton, QListWidget, QListWidgetItem
from PyQt6.QtCore import Qt, pyqtSignal

from ui.drag_drop_popup import DragDropPopup
from ui.file_item_widget import FileItemWidget
from modules.ai_core.prompt_worker import PromptWorker

class FileColumnWidget(QWidget):
    file_added_signal = pyqtSignal(str)

    def __init__(self, title, drop_text, file_types, dialog_filter, subfolder, is_video_col=False, selection_mode="multi"):
        super().__init__()
        self.title = title
        self.drop_text = drop_text
        self.file_types = file_types
        self.dialog_filter = dialog_filter
        self.is_video_col = is_video_col
        self.selection_mode = selection_mode

        self.item_widgets = []
        self.save_dir = os.path.abspath(f"./assets/inputs/{subfolder}")
        os.makedirs(self.save_dir, exist_ok=True)

        layout = QVBoxLayout()
        layout.setContentsMargins(5, 5, 5, 5)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list_widget.setStyleSheet("""
            QListWidget { border: 1px solid #333; border-radius: 5px; background-color: #121212; outline: none; color: white; }
            QListWidget::item { border-bottom: 1px solid #333; padding: 2px; }
        """)
        layout.addWidget(self.list_widget)

        self.btn_add = QPushButton(f"➕ Thêm {title}")
        self.btn_add.setMinimumHeight(45)
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("QPushButton { background-color: #1e1e1e; border: 1px solid #444; border-radius: 5px; color: #c084fc; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #2d2d2d; border-color: #d8b4fe; color: white; }")
        self.btn_add.clicked.connect(self.show_popup)
        layout.addWidget(self.btn_add)

        self.setLayout(layout)
        self.load_existing_files()

    def load_existing_files(self):
        self.list_widget.clear()
        self.item_widgets.clear()
        if os.path.exists(self.save_dir):
            for f in os.listdir(self.save_dir):
                if any(f.lower().endswith(ext) for ext in self.file_types):
                    self.add_item_to_list(os.path.join(self.save_dir, f))

    def add_item_to_list(self, file_path):
        item = QListWidgetItem(self.list_widget)
        widget = FileItemWidget(file_path, self.is_video_col, self.selection_mode)
        widget.check_toggled_signal.connect(self.on_item_checked)
        widget.delete_item_signal.connect(self.remove_item_from_list)

        if self.is_video_col:
            try:
                widget.generate_prompt_signal.connect(self.trigger_prompt_generation)
            except AttributeError:
                pass
        else:
            try:
                widget.edit_outfit_signal.connect(self.open_outfit_editor)
            except AttributeError:
                pass

        item.setSizeHint(widget.sizeHint())
        self.list_widget.setItemWidget(item, widget)
        self.item_widgets.append(widget)

    def on_item_checked(self, checked_file_path, is_checked):
        if self.selection_mode == "single" and is_checked:
            for widget in self.item_widgets:
                try:
                    if widget.file_path != checked_file_path:
                        widget.checkbox.blockSignals(True)
                        widget.checkbox.setChecked(False)
                        widget.checkbox.blockSignals(False)
                except RuntimeError:
                    continue

    def get_selected_files(self):
        selected = []
        for widget in self.item_widgets:
            try:
                if widget.checkbox.isChecked():
                    selected.append(widget.file_path)
            except RuntimeError:
                continue
        return selected

    def show_popup(self):
        main_window = self.window()
        popup = DragDropPopup(self.drop_text, self.file_types, self.dialog_filter, main_window)
        popup.resize(main_window.size())
        popup.file_selected.connect(self.save_and_add_file)
        popup.exec()

    def save_and_add_file(self, original_path):
        file_name = os.path.basename(original_path)
        new_saved_path = os.path.join(self.save_dir, file_name)

        try:
            if os.path.abspath(original_path) != os.path.abspath(new_saved_path):
                shutil.copy2(original_path, new_saved_path)
        except Exception as e:
            print(f"⚠️ Lỗi copy file: {e}")
            new_saved_path = original_path

        self.add_item_to_list(new_saved_path)
        self.file_added_signal.emit(new_saved_path)

    def trigger_prompt_generation(self, video_path, item_widget):
        item_widget.btn_prompt.setText("⏳ Đang gọi AI...")
        item_widget.btn_prompt.setEnabled(False)
        item_widget.btn_prompt.setStyleSheet("background-color: #555; color: white; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;")

        self.worker = PromptWorker(video_path)
        self.worker.finished_signal.connect(lambda msg: self.on_prompt_finished(item_widget, msg))
        self.worker.start()

    def on_prompt_finished(self, item_widget, msg):
        item_widget.btn_prompt.setText(msg)
        if "✅" in msg:
            item_widget.btn_prompt.setStyleSheet("background-color: #28a745; color: white; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;")
            item_widget.check_prompt_exists()
        else:
            item_widget.btn_prompt.setStyleSheet("background-color: #dc3545; color: white; font-weight: bold; border-radius: 3px; padding: 4px 10px; font-size: 11px; border: none;")
        item_widget.btn_prompt.setEnabled(True)

    def remove_item_from_list(self, deleted_widget):
        if deleted_widget in self.item_widgets:
            self.item_widgets.remove(deleted_widget)
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if self.list_widget.itemWidget(item) == deleted_widget:
                self.list_widget.takeItem(i)
                break

    def open_outfit_editor(self, file_path):
        from ui.outfit_editor_popup import OutfitEditorPopup
        popup = OutfitEditorPopup(file_path, self.window())

        # Nhận danh sách file mới được tạo ra và update UI
        popup.outfits_generated_signal.connect(self.add_new_generated_images)
        popup.exec()

    def add_new_generated_images(self, new_paths):
        # Tự động add từng file kết quả vừa tạo vào cột UI
        for path in new_paths:
            self.add_item_to_list(path)