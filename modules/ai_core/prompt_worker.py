import os
from PyQt6.QtCore import QThread, pyqtSignal

class PromptWorker(QThread):
    finished_signal = pyqtSignal(str)

    def __init__(self, video_path):
        super().__init__()
        self.video_path = video_path

    def run(self):
        from modules.ai_core.ai_prompt_gen import extract_prompt_from_video
        try:
            prompts = extract_prompt_from_video(self.video_path)
            if prompts:
                prompt_dir = os.path.abspath("./assets/prompts")
                os.makedirs(prompt_dir, exist_ok=True)

                base_name = os.path.splitext(os.path.basename(self.video_path))[0]
                txt_path = os.path.join(prompt_dir, f"Prompt_{base_name}.txt")

                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(f"BỘ PROMPT TỪ VIDEO: {os.path.basename(self.video_path)}\n")
                    f.write("="*50 + "\n\n")
                    for i, scene_text in enumerate(prompts):
                        f.write(f"--- CẢNH {i+1} ---\n{scene_text}\n\n")

                self.finished_signal.emit("✅ Đã tạo xong!")
            else:
                self.finished_signal.emit("❌ Lỗi API!")
        except Exception as e:
            self.finished_signal.emit("❌ Lỗi kết nối!")