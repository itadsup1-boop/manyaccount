import os
import time
import re
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys


def generate_veo_video_batch(image_src, prompts, base_output_name, progress_callback=None, check_cancel_callback=None):
    def log_progress(status, note, current_file=""):
        prefix = f"[{current_file}] " if current_file else "[HỆ THỐNG] "
        print(f"\n{prefix}[{status}] {note}")
        if progress_callback: progress_callback(status, note)

    def check_abort():
        if check_cancel_callback and check_cancel_callback():
            raise Exception("USER_CANCEL")

    affiliate_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    user_data_dir = os.path.join(affiliate_root, "assets", "grok")
    download_dir = os.path.join(affiliate_root, "assets", "downloads")
    os.makedirs(download_dir, exist_ok=True)

    log_progress("MỞ TRÌNH DUYỆT", "Đang dùng Undetected-Chromedriver...")

    options = uc.ChromeOptions()
    options.add_argument(f"--user-data-dir={user_data_dir}")
    options.add_argument('--no-first-run')
    options.add_argument('--no-service-autorun')
    options.add_argument('--password-store=basic')
    options.add_argument('--profile-directory=Default')

    prefs = {
        "download.default_directory": download_dir,
        "download.prompt_for_download": False,
        "profile.default_content_settings.popups": 0,
        "safebrowsing.enabled": True
    }
    options.add_experimental_option("prefs", prefs)

    try:
        driver = uc.Chrome(options=options, use_subprocess=True)
        driver.execute_cdp_cmd("Browser.setDownloadBehavior", {
            "behavior": "allow",
            "downloadPath": download_dir,
            "eventsEnabled": True
        })

        time.sleep(3)

    except Exception as e:
        log_progress("LỖI KHỞI ĐỘNG", f"Không thể mở Undetected Chrome: {e}")
        return {"status": "error", "message": str(e)}

    try:
        check_abort()
        log_progress("TRUY CẬP", "Đang dùng giao thức CDP để gọi Grok...")

        driver.execute_cdp_cmd('Target.createTarget', {'url': 'https://grok.com/imagine'})
        time.sleep(3)

        driver.switch_to.window(driver.window_handles[-1])

        success_nav = False
        for i in range(20):
            if "grok.com" in driver.current_url:
                success_nav = True
                break
            time.sleep(1)

        if not success_nav:
            raise Exception("Không thể kết nối đến Grok. Hãy kiểm tra kết nối mạng!")

        time.sleep(2)
        if "login" in driver.current_url.lower() or "sign-in" in driver.current_url.lower():
            raise Exception("Chưa đăng nhập Grok. Hãy dùng nút Quản Lý Chrome để Đăng nhập trước!")

        log_progress("CHỜ GIAO DIỆN", "Đã vào web thành công! Đang tìm khung chat...")
        wait_short = WebDriverWait(driver, 30)

        textarea = None
        selectors = ["textarea", "div[contenteditable='true']", "div[role='textbox']"]
        for sel in selectors:
            try:
                textarea = wait_short.until(EC.presence_of_element_located((By.CSS_SELECTOR, sel)))
                if textarea: break
            except: continue

        if not textarea:
            raise Exception("Không tìm thấy khung chat! Hãy kiểm tra giao diện Grok.")

        check_abort()
        time.sleep(1)

        log_progress("CẤU HÌNH", "Kiểm tra trạng thái tab Video...")
        try:
            video_btn_xpath = "//button[@role='radio' and .//span[text()='Video']]"
            video_btn = wait_short.until(EC.presence_of_element_located((By.XPATH, video_btn_xpath)))
            if video_btn.get_attribute("aria-checked") == "false":
                log_progress("CẤU HÌNH", "Đang click chuyển sang chế độ tạo Video...")
                driver.execute_script("arguments[0].click();", video_btn)
                time.sleep(1.5)
        except Exception:
            log_progress("CẢNH BÁO", "Không tìm thấy nút Video. Vẫn tiếp tục chạy...")

        check_abort()

        if image_src and os.path.exists(image_src):
            log_progress("UPLOAD", f"Đang đẩy file {os.path.basename(image_src)} lên...")
            file_input = wait_short.until(EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="file"]')))
            file_input.send_keys(os.path.abspath(image_src))
            for _ in range(5):
                time.sleep(1)
                check_abort()

        successful_files = []
        download_selectors = 'button[aria-label="Tải xuống"], button[aria-label="Download"]'

        for idx in range(len(prompts)):
            check_abort()

            current_prompt = prompts[idx]

            scene_name = base_output_name.replace(".mp4", f"_Canh_{idx+1}.mp4")
            save_path = os.path.join(download_dir, scene_name)

            log_progress(f"TIẾN TRÌNH {idx+1}/{len(prompts)}", "="*40, scene_name)
            log_progress("NHẬP PROMPT", f"Đang điền kịch bản (Đã bọc màng lọc chống Emoji)...", scene_name)

            fresh_textarea = wait_short.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "textarea, div[contenteditable='true']")))
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", fresh_textarea)
            fresh_textarea.click()
            time.sleep(0.5)

            try: fresh_textarea.clear()
            except: pass
            fresh_textarea.send_keys(Keys.CONTROL + "a")
            fresh_textarea.send_keys(Keys.BACKSPACE)
            time.sleep(0.5)

            safe_prompt = re.sub(r'[^\u0000-\uFFFF]', '', current_prompt)

            fresh_textarea.send_keys(safe_prompt)
            time.sleep(1.5)

            check_abort()
            btns_before = len(driver.find_elements(By.CSS_SELECTOR, download_selectors))

            log_progress("RENDER", "Đang tìm và bấm nút Gửi lệnh...", scene_name)
            try:
                submit_selectors = (
                    'button[type="submit"], '
                    'button[aria-label="Submit"], '
                    'button[aria-label="Tạo video"], '
                    'button[aria-label="Create video"], '
                    'button[aria-label="Make video"]'
                )
                wait_short.until(EC.presence_of_all_elements_located((By.CSS_SELECTOR, submit_selectors)))
                all_submit_btns = [btn for btn in driver.find_elements(By.CSS_SELECTOR, submit_selectors) if btn.is_displayed()]

                if not all_submit_btns:
                    raise Exception("Không tìm thấy nút gửi lệnh.")

                target_submit_btn = all_submit_btns[-1]
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_submit_btn)
                time.sleep(0.5)
                try: ActionChains(driver).move_to_element(target_submit_btn).click().perform()
                except: driver.execute_script("arguments[0].click();", target_submit_btn)

            except Exception as e:
                raise Exception(f"Lỗi ở video thứ {idx+1}: {str(e)}")

            log_progress("ĐANG ĐỢI", "Đã gửi lệnh! Đang chờ khung video xuất hiện...", scene_name)

            for wait_time in range(12):
                check_abort()
                time.sleep(5)
                current_btns = driver.find_elements(By.CSS_SELECTOR, download_selectors)
                if len(current_btns) > btns_before: break

            log_progress("ĐANG RENDER", "Đang chờ tiến trình chạy đến 100% (Tối đa 3 phút)...", scene_name)
            for wait_time in range(36):
                check_abort()
                time.sleep(5)
                try:
                    loading_elements = driver.find_elements(By.XPATH, "//*[contains(text(), 'Đang tạo') or contains(text(), 'Hủy bỏ') or contains(text(), 'Generating') or contains(text(), 'Cancel')]")
                    is_loading = any(el.is_displayed() for el in loading_elements)
                    if not is_loading:
                        time.sleep(3)
                        break
                except: pass

            check_abort()
            current_btns = driver.find_elements(By.CSS_SELECTOR, download_selectors)
            if not current_btns:
                raise Exception("Render xong nhưng không tìm thấy nút Tải xuống.")

            target_download_btn = current_btns[-1]
            files_before_download = set(os.listdir(download_dir))

            log_progress("TẢI XUỐNG", "Video ĐÃ CHÍN! Đang tiến hành click Tải về...", scene_name)

            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_download_btn)
                time.sleep(1)
                try: driver.execute_script("arguments[0].click();", target_download_btn)
                except: ActionChains(driver).move_to_element(target_download_btn).click().perform()
                log_progress("TẢI XUỐNG", "Đã bấm lệnh tải thành công!", scene_name)
            except Exception as e:
                raise Exception(f"Lỗi khi bấm nút Tải xuống: {str(e)}")

            log_progress("ĐANG LƯU", "Đang theo dõi tiến trình tải file...", scene_name)
            download_timeout = 60
            start_time = time.time()
            downloaded_new_file = None

            while time.time() - start_time < download_timeout:
                check_abort()
                current_files = set(os.listdir(download_dir))
                new_files = current_files - files_before_download
                is_downloading = any(fname.endswith('.crdownload') or fname.endswith('.tmp') for fname in current_files)

                if new_files and not is_downloading:
                    for nf in new_files:
                        if not nf.endswith('.crdownload') and not nf.endswith('.tmp'):
                            downloaded_new_file = nf
                            break
                    if downloaded_new_file: break
                time.sleep(1)

            if not downloaded_new_file:
                raise Exception(f"Lỗi: Quá thời gian chờ tải file {scene_name}.")

            original_file_path = os.path.join(download_dir, downloaded_new_file)
            if os.path.exists(save_path): os.remove(save_path)
            os.rename(original_file_path, save_path)

            log_progress("HOÀN TẤT", f"Đã lưu thành công tại: {save_path}", scene_name)
            successful_files.append(save_path)

            log_progress("CHUẨN BỊ", "Đang dọn dẹp giao diện để chạy tiếp cảnh sau...", scene_name)
            try:
                while len(driver.window_handles) > 2:
                    driver.switch_to.window(driver.window_handles[-1])
                    driver.close()

                driver.switch_to.window(driver.window_handles[1])

                time.sleep(1)
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            except Exception: pass
            time.sleep(2)

        time.sleep(2)
        driver.quit()
        return {"status": "success", "files": successful_files}

    except Exception as e:
        error_msg = str(e)
        if error_msg == "USER_CANCEL":
            log_progress("ĐÃ HỦY", "Bot đã đóng vì nhận được lệnh Dừng từ bạn.")
        else:
            log_progress("LỖI NẶNG", f"Gặp sự cố: {error_msg}")

        time.sleep(5)
        try: driver.quit()
        except: pass
        return {"status": "error", "message": error_msg}