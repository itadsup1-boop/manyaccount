import os
import undetected_chromedriver as uc

def open_profile_manager():
    user_data_dir = os.path.abspath("./assets/chrome_profile_uc")
    os.makedirs(user_data_dir, exist_ok=True)

    print("🚀 Đang khởi động Chrome Profile Manager...")

    options = uc.ChromeOptions()
    options.add_argument(f"--user-data-dir={user_data_dir}")
    options.add_argument('--no-first-run')
    options.add_argument('--no-service-autorun')
    options.add_argument('--password-store=basic')

    try:
        driver = uc.Chrome(options=options, use_subprocess=True, version_main=145)

        print("="*60 + "\n")

        input("🛑 KHI NÀO THAO TÁC XONG: Hãy bấm phím [ENTER] tại màn hình đen này để đóng trình duyệt và lưu Profile...")

        print("💾 Đang lưu Profile và đóng trình duyệt...")
        driver.quit()
        print("🎉 XONG! Bây giờ bạn có thể chạy file bot chính (grok_bot.py).")

    except Exception as e:
        print(f"\n❌ LỖI KHỞI ĐỘNG: {e}")
        print("Gợi ý: Hãy chắc chắn rằng bạn đã ĐÓNG HẾT các cửa sổ Chrome ẩn danh trước đó rồi mới chạy file này.")

if __name__ == "__main__":
    open_profile_manager()