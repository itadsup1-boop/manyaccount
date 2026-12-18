from google import genai
import time
import os
import json
from google.genai import types

CURRENT_FILE_PATH = os.path.abspath(__file__)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE_PATH)))

CONFIG_DIR = os.path.join(BASE_DIR, "assets", "config")
CONFIG_FILE = os.path.join(CONFIG_DIR, "gemini_api.json")
def load_config():
    if not os.path.exists(CONFIG_DIR):
        os.makedirs(CONFIG_DIR, exist_ok=True)

    if not os.path.exists(CONFIG_FILE):
        default_config = {
            "api_keys": [],
            "current_key_index": 0
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(default_config, f, indent=4)
        return default_config

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

print(f"📂 [DEBUG] Đang tìm config tại: {CONFIG_FILE}")

def save_config(config_data):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=4)

config = load_config()

def get_current_client():
    current_config = load_config()
    keys = current_config.get("api_keys", [])
    print(CONFIG_FILE)
    if not keys or "DIEN_API_KEY" in keys[0]:
        print(f"⚠️ CẢNH BÁO: Vui lòng mở file:\n👉 {CONFIG_FILE}\nvà điền API Key thật của bạn vào!")
        return None

    index = current_config.get("current_key_index", 0)

    if index >= len(keys):
        index = 0
        current_config["current_key_index"] = index
        save_config(current_config)

    return genai.Client(api_key=keys[index])

def switch_to_next_key():
    current_config = load_config()
    keys = current_config.get("api_keys", [])
    if not keys: return None

    current_index = current_config.get("current_key_index", 0)
    next_index = (current_index + 1) % len(keys)

    current_config["current_key_index"] = next_index
    save_config(current_config)

    print(f"🔄 Đã lưu và chuyển sang API Key thứ {next_index + 1}...")
    return get_current_client()

def extract_prompt_from_video(video_path):
    if not os.path.exists(video_path):
        return None

    client = get_current_client()
    if not client: return None

    current_config = load_config()
    keys = current_config.get("api_keys", [])
    max_retries = len(keys)

    for attempt in range(max_retries):
        current_config = load_config()
        current_index = current_config.get("current_key_index", 0)
        try:
            print(f"Đang upload '{os.path.basename(video_path)}' lên Gemini (Dùng Key số {current_index + 1})...")
            video_file = client.files.upload(file=video_path)

            while video_file.state.name == "PROCESSING":
                time.sleep(5)
                video_file = client.files.get(name=video_file.name)

            if video_file.state.name == "FAILED":
                return None

            # =================================================================
            # 1. ĐỌC HƯỚNG DẪN TỪ FILE TEXT (KHÔNG DÙNG FIX CỨNG NỮA)
            # =================================================================
            prompt_instruction = "Phân tích video và mô tả hành động chính của nhân vật bằng một câu ngắn gọn." # Câu dự phòng nếu file lỗi
            motion_txt_path = os.path.join(BASE_DIR, "assets", "prompts", "motion_analysis.txt")

            if os.path.exists(motion_txt_path):
                try:
                    with open(motion_txt_path, "r", encoding="utf-8") as f:
                        content = f.read().strip()
                        if content:
                            prompt_instruction = content
                            print(f"📖 Đã nạp kịch bản phân tích từ: motion_analysis.txt")
                except Exception as e:
                    print(f"⚠️ Lỗi đọc file motion_analysis.txt: {e}")
            else:
                print("⚠️ Không tìm thấy motion_analysis.txt, dùng kịch bản dự phòng!")

            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[video_file, prompt_instruction],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "scenes": types.Schema(
                                type=types.Type.ARRAY,
                                items=types.Schema(type=types.Type.STRING),
                                description="Danh sách các đoạn prompt tiếng Anh cho từng phân cảnh"
                            )
                        }
                    )
                )
            )

            data = json.loads(response.text)
            scenes_array = data.get("scenes", [])

            try:
                client.files.delete(name=video_file.name)
            except:
                pass

            return scenes_array

        except Exception as e:
            error_str = str(e).lower()
            print(f"⚠️ Lỗi ở Key số {current_index + 1}: {error_str}")

            if any(err in error_str for err in ["429", "400", "503", "unavailable", "exhausted", "invalid", "quota"]):
                print("🚨 Server Google đang quá tải hoặc kẹt Key. Nghỉ 5 giây rồi xoay Key thử lại...")
                time.sleep(5) # Ép kịch bản nghỉ 5s cho server Google "thở"
                client = switch_to_next_key()
            else:
                return None
    return None