import os
import json
from google import genai
from google.genai import types
import PIL.Image

def get_active_gemini_key():
    config_path = os.path.abspath("./assets/config/gemini_api.json")

    if not os.path.exists(config_path):
        raise Exception(f"Không tìm thấy file cấu hình API tại: {config_path}")

    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        api_keys = data.get("api_keys", [])
        current_index = data.get("current_key_index", 0)

        if not api_keys:
            raise Exception("Danh sách API Key trong file JSON đang trống!")

        if current_index < 0 or current_index >= len(api_keys):
            current_index = 0

        return api_keys[current_index]

    except json.JSONDecodeError:
        raise Exception("File gemini_api.json bị sai định dạng JSON!")
    except Exception as e:
        raise Exception(f"Lỗi khi đọc file API Key: {str(e)}")


def generate_gemini_image(char_img_path, frame_img_path, prompt, output_path):

    try:
        GEMINI_API_KEY = get_active_gemini_key()
    except Exception as e:
        raise Exception(f"Lỗi khởi tạo Gemini API: {e}")

    client = genai.Client(api_key=GEMINI_API_KEY)

    print(f"\n-> [GEMINI API] Đang chuẩn bị tạo ảnh...")
    print(f"-> [GEMINI API] Đang sử dụng API Key bắt đầu bằng: {GEMINI_API_KEY[:10]}***")

    try:
        img1_character = PIL.Image.open(char_img_path)
        img2_frame = PIL.Image.open(frame_img_path)

        print("-> [GEMINI API] Đang gửi 2 ảnh + Lệnh JSON cho AI xử lý trực tiếp...")

        response = client.models.generate_content(
            model='gemini-3-flash-image',
            contents=[img1_character, img2_frame, prompt],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(
                    aspect_ratio="16:9"
                )
            )
        )

        success = False
        for part in response.parts:
            if part.inline_data:
                with open(output_path, "wb") as f:
                    f.write(part.inline_data.data)
                success = True
                break

        if not success:
            raise Exception("AI chạy xong nhưng không trả về tấm ảnh nào!")

        print(f"-> [GEMINI API] ✅ TẠO ẢNH THÀNH CÔNG BẰNG NANO BANANA 2!")

    except Exception as e:
        raise Exception(f"LỖI TẠO ẢNH TỪ GEMINI: {str(e)}")

    return output_path