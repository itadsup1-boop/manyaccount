#!/bin/bash
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$PROJECT_ROOT"

stop_existing_telegram_bot() {
    # Dừng đúng các tiến trình của Telegram bot trong project này. Không dùng
    # pkill python chung vì còn nhiều worker Python khác đang chạy.
    local pids=()
    while read -r pid cmd; do
        case "$cmd" in
            *python*tele_desktop_app.py*|*python*apps/telegram_bot/tele_bot.py*)
                [ "$pid" = "$$" ] || pids+=("$pid")
                ;;
        esac
    done < <(ps -eo pid=,args=)

    # Nếu bot được khởi chạy bằng đường dẫn tương đối hoặc đã đổi tên argv,
    # dùng chính file lock để tìm thêm tiến trình đang giữ polling.
    if command -v fuser >/dev/null 2>&1; then
        for pid in $(fuser "$PROJECT_ROOT/data/telegram_bot.polling.lock" 2>/dev/null || true); do
            [ "$pid" = "$$" ] || pids+=("$pid")
        done
    fi

    [ "${#pids[@]}" -eq 0 ] && return
    echo "🛑 Đang dừng bot Telegram cũ: ${pids[*]}"
    kill -TERM "${pids[@]}" 2>/dev/null || true
    for _ in 1 2 3 4 5; do
        sleep 1
        local alive=()
        for pid in "${pids[@]}"; do
            if kill -0 "$pid" 2>/dev/null; then alive+=("$pid"); fi
        done
        [ "${#alive[@]}" -eq 0 ] && break
        pids=("${alive[@]}")
    done
    if [ "${#pids[@]}" -gt 0 ]; then
        echo "⚠️ Bot cũ chưa thoát, buộc dừng: ${pids[*]}"
        kill -KILL "${pids[@]}" 2>/dev/null || true
    fi
}

stop_existing_telegram_bot

mkdir -p "$PROJECT_ROOT/data/logs"
LOG_FILE="$PROJECT_ROOT/data/logs/tele_bot_$(date +%Y%m%d_%H%M%S).log"

echo "========================================"
echo " KHỞI ĐỘNG TELEGRAM BOT"
echo " Log file: $LOG_FILE"
echo "========================================"

source "$PROJECT_ROOT/.venv/bin/activate"
python3 -u "$PROJECT_ROOT/apps/telegram_bot/tele_desktop_app.py" 2>&1 | tee "$LOG_FILE"
