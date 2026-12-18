import os
import time
import base64
import re
from playwright.sync_api import sync_playwright

def run_google_labs_flow(base_image_path, parts_data):

    affiliate_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    USER_DATA_DIR = os.path.join(affiliate_root, "assets", "nano_banana")
    TARGET_DIR = os.path.join(affiliate_root, "assets", "inputs", "images")
    os.makedirs(USER_DATA_DIR, exist_ok=True)
    os.makedirs(TARGET_DIR, exist_ok=True)
    print(TARGET_DIR)
    downloaded_images = []
    captured_urls = []
    is_prompt_sent = False


    items = []
    if parts_data.get("mu"): items.append("hat on the head")
    if parts_data.get("ao"): items.append("top clothing on upper body")
    if parts_data.get("quan"): items.append("bottom clothing on lower body")
    if parts_data.get("giay"): items.append("shoes on feet")
    if parts_data.get("pk_trai"): items.append("accessory on the left side")
    if parts_data.get("pk_phai"): items.append("accessory on the right side")

    items_text = ", ".join(items) if items else "clothing"

    if parts_data.get("nhan_vat"):
        print("➡️ [PROMPT TYPE NANO BANANA]: Chế độ (1) Sao chép nhân vật & giữ nguyên dáng Video")
        prompt_file = os.path.join(affiliate_root, "assets", "prompts", "prompt_sao_chep_dang.txt")
        default_text = "Replace the person in the main image with the character, face, hair, and clothing matching the reference image.\nMust strictly keep the original pose, body position, proportions, and background exactly the same without any changes."
        
        if not os.path.exists(prompt_file):
            os.makedirs(os.path.dirname(prompt_file), exist_ok=True)
            try:
                with open(prompt_file, "w", encoding="utf-8") as f:
                    f.write(default_text)
            except: pass
            
        dynamic_prompt = ""
        try:
            with open(prompt_file, "r", encoding="utf-8") as f:
                dynamic_prompt = f.read().strip()
        except: pass
        
        if not dynamic_prompt:
            dynamic_prompt = default_text
    else:
        dynamic_prompt = f"""Edit the image while preserving the original person completely: keep face, body, pose, background unchanged.
                        Only apply the following items from reference images: {items_text}.
                        STRICT RULE:
                        - Only modify regions that correspond to provided reference images.
                        - Do not generate new clothing or accessories.
                        - If something is not provided, keep it exactly as original.
                        - No extra clothing, no duplicated items, no incorrect placement.
                        Ensure: realistic fit to body proportions, correct lighting, and natural blending."""

    with sync_playwright() as p:
        print("🌐 [BOT] Đang khởi động trình duyệt...")
        
        # Đưa cấu hình chuẩn ra một biến chung để dùng cho cả Try và Except
        browser_args = [
            '--no-sandbox',
            '--disable-setuid-sandbox',
            '--disable-blink-features=AutomationControlled',
            '--profile-directory=Default',
            '--password-store=basic'
        ]
        
        try:
            browser_context = p.chromium.launch_persistent_context(
                user_data_dir=USER_DATA_DIR,
                channel="chrome", # BẮT BUỘC PHẢI CÓ để mở Chrome xịn
                headless=False,
                args=browser_args,
                viewport={'width': 1280, 'height': 720},
                accept_downloads=True,
                handle_sigint=False
                # ĐÃ XÓA user_agent giả để Google không nghi ngờ
            )
        except Exception as str_e:
            lock_path = os.path.join(USER_DATA_DIR, "SingletonLock")
            if os.path.exists(lock_path):
                try:
                    os.remove(lock_path)
                    print("♻️ [BOT] Đã tự động gỡ file Lock ảo bị kẹt, đang thử khởi động lại Chrome...")
                    browser_context = p.chromium.launch_persistent_context(
                        user_data_dir=USER_DATA_DIR,
                        channel="chrome", 
                        headless=False,
                        args=browser_args, 
                        viewport={'width': 1280, 'height': 720},
                        accept_downloads=True,
                        handle_sigint=False
                    )
                except Exception as retry_e:
                    return {"status": "error", "message": f"Vẫn bị Khóa Profile! Khả năng cao có tiến trình Chrome ngầm trong Task Manager. Hãy End Task hết."}
            else:
                return {"status": "error", "message": f"Lỗi khởi động trình duyệt: {str(str_e)}"}
        page = browser_context.pages[0] if browser_context.pages else browser_context.new_page()

        # --- HOOK QUÉT LINK NETWORK ---
        def handle_response(response):
            nonlocal is_prompt_sent
            url = response.url
            if is_prompt_sent and response.status == 200:
                c_type = response.headers.get("content-type", "").lower()
                if "storage.googleapis.com" in url and "image" in c_type:
                    if url not in captured_urls:
                        captured_urls.append(url)
                        print(f"🎯 [BẮT ĐƯỢC LINK {len(captured_urls)}]: {url[:80]}...")

        page.on("response", handle_response)

        try:
            print("🌐 [BOT] Truy cập Flow...")
            page.goto("https://labs.google/fx/tools/flow", timeout=60000)
            page.wait_for_load_state("networkidle")

            try: page.get_by_role("button", name="Create with Flow").click(timeout=5000)
            except: pass

            print("🖱️ [BOT] Tạo Project mới...")
            page.get_by_role("button", name="New project").click(timeout=15000)
            page.wait_for_timeout(3000)

            # --- SETUP THÔNG SỐ ---
            print("⚙️ [BOT] Cài đặt thông số AI...")
            try:
                page.locator("button:has-text('Nano Banana')").first.click(timeout=10000)
                page.wait_for_timeout(1000)
                for tab in ['Image', '9:16', 'x2']:
                    try: page.locator(f"button[role='tab']:has-text('{tab}')").first.click(timeout=2000)
                    except: pass
                page.locator("body").click(position={"x": 10, "y": 10})
                page.wait_for_timeout(1000)
            except: pass

            # --- BƯỚC 1: UPLOAD ---
            upload_list = [base_image_path] + [v for v in parts_data.values() if v]
            print(f"☁️ [BOT] Upload {len(upload_list)} ảnh mẫu...")
            for path in upload_list:
                if os.path.exists(path):
                    fname = os.path.basename(path)
                    page.locator("button:has(i:text-is('add_2')), button:has(i:text-is('add'))").last.click()
                    page.locator("input[type='file']").last.set_input_files(path)
                    page.locator(f"text=\"{fname}\"").last.wait_for(state="visible", timeout=60000)
                    page.locator("body").click(position={"x": 10, "y": 10})
                    page.wait_for_timeout(1000)

            # --- BƯỚC 2: NHẶT ẢNH ---
            print("🖱️ [BOT] Nhặt ảnh vào ô Chat...")
            for path in upload_list:
                fname = os.path.basename(path)
                page.locator("button:has(i:text-is('add_2')), button:has(i:text-is('add'))").last.click()
                page.wait_for_timeout(1500)
                page.locator("div[data-testid='virtuoso-item-list']").locator(f"text=\"{fname}\"").last.click()
                page.wait_for_timeout(1000)

            # --- BƯỚC 3: GỬI LỆNH & ĐỌC X-SỐ LƯỢNG ---
            print("🚀 [BOT] Gửi Prompt tối ưu...")
            chat_input = page.locator('div[role="textbox"][contenteditable="true"]').first
            chat_input.fill(dynamic_prompt)

            expected_count = 1
            try:
                txt = page.locator("body").locator("text=/Nano Banana.*x.*/i").first.inner_text()
                match = re.search(r'x(\d+)', txt, re.I)
                if match: expected_count = int(match.group(1))
                print(f"✅ [BOT] Chờ render x{expected_count}")
            except: pass

            is_prompt_sent = True
            chat_input.press("Enter")

            print(f"⏳ [BOT] BƯỚC 4: AI đang vẽ... Đang canh me {expected_count} link...")
            start_wait = time.time()
            MAX_WAIT = 240

            while (time.time() - start_wait) < MAX_WAIT:
                print(f"⏳ Đang quét... (Đã gom: {len(captured_urls)}/{expected_count} link) - {int(time.time() - start_wait)}s")

                if len(captured_urls) >= expected_count:
                    print(f"✅ [BOT] Đã gom đủ {len(captured_urls)} link. Đợi thêm 5s cho ổn định...")
                    time.sleep(5)
                    break

                failed_cards = page.locator("div:has-text('Failed')")
                if failed_cards.count() > 0:
                    print(f"⚠️ Phát hiện {failed_cards.count()} card Failed, đang bấm Retry...")
                    retry_btns = page.locator("button:has(i:text-is('refresh'))")
                    for i in range(retry_btns.count()):
                        try:
                            btn = retry_btns.nth(i)
                            if btn.is_visible():
                                btn.click()
                                time.sleep(2)
                        except: pass
                    start_wait += 5

                    # 3. KIỂM TRA NÚT DOWNLOAD VẬT LÝ
                if page.locator("button:has(i:text-is('download'))").last.is_visible():
                    if len(captured_urls) >= expected_count:
                        break
                    else:
                        time.sleep(2)

                time.sleep(5)

            success = True if len(captured_urls) > 0 else False

            # --- BƯỚC 5: TẢI VỀ ---
            if success:
                print(f"📥 [BOT] Tải {len(captured_urls)} ảnh về {TARGET_DIR}...")
                for idx, url in enumerate(captured_urls):
                    try:
                        filename = f"gen_res_{int(time.time())}_{idx}.png"
                        save_path = os.path.join(TARGET_DIR, filename)
                        img_b64 = page.evaluate("""async (url) => {
                            const r = await fetch(url); const b = await r.blob();
                            return new Promise(ok => {
                                const rd = new FileReader();
                                rd.onloadend = () => ok(rd.result.split(',')[1]);
                                rd.readAsDataURL(b);
                            });
                        }""", url)
                        with open(save_path, "wb") as f: f.write(base64.b64decode(img_b64))
                        downloaded_images.append(save_path)
                        print(f"✅ ĐÃ LƯU: {filename}")
                    except: pass

            return {"status": "success", "files": downloaded_images}
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            print("🧹 Xong việc, dọn dẹp trình duyệt.")
            try:
                page.wait_for_timeout(3000) 
                browser_context.close()
            except: pass