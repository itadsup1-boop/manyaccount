#!/bin/bash
echo "========================================"
echo " KHỞI ĐỘNG TOOL BÁO MẠNG (ARTICLE)"
echo "========================================"

# Lấy thư mục gốc dự án
PROJECT_ROOT="$( cd "$( dirname "${BASH_SOURCE[0]}" )/../.." && pwd )"
cd "$PROJECT_ROOT"

# Kiểm tra virtual environment
if [ -d "$PROJECT_ROOT/.venv" ]; then
    source "$PROJECT_ROOT/.venv/bin/activate"
else
    echo "⚠️ Không tìm thấy môi trường ảo ở $PROJECT_ROOT/.venv"
    echo "Vui lòng kiểm tra lại!"
    exit 1
fi

# Chạy giao diện Desktop cho Bài báo
python3 "$PROJECT_ROOT/apps/creator_article/article_desktop_app.py"
