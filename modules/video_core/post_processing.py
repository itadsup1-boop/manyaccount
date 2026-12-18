import os
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = [
    'https://www.googleapis.com/auth/drive.file',
    'https://www.googleapis.com/auth/spreadsheets'
]

def get_google_creds():
    affiliate_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    config_dir = os.path.join(affiliate_root, "assets", "config")
    os.makedirs(config_dir, exist_ok=True)
    cred_path = os.path.join(config_dir, 'credentials.json')
    token_path = os.path.join(config_dir, 'token.json')

    if not os.path.exists(cred_path):
        raise Exception(f"Thiếu file 'credentials.json'. Vui lòng để tại đường dẫn: {cred_path}")

    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                # Nếu đổi SCOPES mà bị lỗi thì bắt đăng nhập lại
                os.remove(token_path)
                flow = InstalledAppFlow.from_client_secrets_file(cred_path, SCOPES)
                creds = flow.run_local_server(port=0)
        else:
            flow = InstalledAppFlow.from_client_secrets_file(cred_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, 'w') as token:
            token.write(creds.to_json())

    return creds

def upload_video_to_drive(file_path, file_name, drive_folder_name="Veo_Auto_Videos"):
    creds = get_google_creds()
    service = build('drive', 'v3', credentials=creds)

    query = f"mimeType='application/vnd.google-apps.folder' and name='{drive_folder_name}' and trashed=false"
    response = service.files().list(q=query, spaces='drive', fields='files(id, name)').execute()
    folders = response.get('files', [])

    if not folders:
        print(f"Đang tạo thư mục '{drive_folder_name}' trên Google Drive...")
        folder_metadata = {'name': drive_folder_name, 'mimeType': 'application/vnd.google-apps.folder'}
        folder = service.files().create(body=folder_metadata, fields='id').execute()
        folder_id = folder.get('id')
    else:
        folder_id = folders[0].get('id')

    file_metadata = {'name': file_name, 'parents': [folder_id]}
    media = MediaFileUpload(file_path, mimetype='video/mp4', resumable=True)

    print(f"Đang tải file lên Drive (vào thư mục {drive_folder_name})...")
    file = service.files().create(body=file_metadata, media_body=media, fields='id').execute()
    file_id = file.get('id')

    service.permissions().create(fileId=file_id, body={'type': 'anyone', 'role': 'reader'}).execute()
    file_link = service.files().get(fileId=file_id, fields='webViewLink').execute()

    return file_link.get('webViewLink')

def save_link_to_sheet(web_app_url, file_name, file_link):
    import datetime
    import requests

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    payload = {
        "timestamp": now_str,
        "file_name": file_name,
        "file_link": file_link
    }

    print("Đang gửi dữ liệu qua Google Apps Script Web App...")
    try:
        response = requests.post(web_app_url, json=payload)

        if response.status_code == 200 and "success" in response.text:
            print("✅ Đã ghi thành công vào Google Sheets!")
        else:
            raise Exception(f"Lỗi từ Web App: {response.text}")
    except Exception as e:
        raise Exception(f"Lỗi kết nối Web App: {e}")