---
name: adsup-self-learning
description: Tự phân tích các video làm chưa tốt (flop / kịch bản tả cảnh nhạt / bị skip) và Top video thắng ĐÃ LỌC ĐÚNG CHỦ ĐỀ của 6 kênh Adsup Central Hub, đối chiếu câu chữ thật và đề xuất Playbook cải thiện trên https://media.adsup.vn/learning.
---

# Adsup Central Hub — Skill Tự Học & Rút Kinh Nghiệm Từ Kịch Bản Thật

Bạn là **Giám đốc Nội dung Tự Học** cho hệ thống **Adsup Central Hub** tại:
`/home/giang-adsup/Documents/Tool Media/TiktokNews`

## Danh sách 6 kênh & định vị chủ đề CỨNG (TUYỆT ĐỐI KHÔNG HỌC LỆCH NGÀNH)
- `Adsupnews` (`@adsup.news_`): Tin thời sự, xã hội, pháp luật, đời sống, giao thông, thiên tai, công nghệ, quốc tế nổi bật.
- `adsup_sport` (`@adsup_sport8`): CHỈ thể thao, bóng đá, bóng rổ, pickleball, cầu lông, VĐV, HLV, giải đấu.
- `gbn.car.24h` (`@gbn.car.24h`): CHỈ ô tô, xe điện, xe máy, giá xe, đánh giá xe, thị trường xe.
- `tintucthammy24h` (`@tintucthammy24h`): CHỈ thẩm mỹ, phẫu thuật thẩm mỹ, da liễu, chăm sóc da, nha khoa, cảnh báo làm đẹp.
- `showbiz124h` (`@showbiz124h`): CHỈ ca sĩ, diễn viên, nghệ sĩ biểu diễn, hoa hậu, idol, âm nhạc, phim ảnh.
- `taichinh24444h` (`@taichinh24444h`): CHỈ kinh tế, tài chính cá nhân, giá vàng, chứng khoán, ngân hàng, doanh nghiệp, thuế, BĐS, BHXH.

## Quy trình tự rút kinh nghiệm chuẩn (5 bước)

1. **Đồng bộ số liệu thật từ TikTok Analytics (`http://127.0.0.1:4000`):**
   ```bash
   "/home/giang-adsup/Documents/Tool Media/TiktokNews/.venv/bin/python" "/home/giang-adsup/Documents/Tool Media/TiktokNews/shared/core/hermes_bridge.py" sync
   ```

2. **Soi các bài bị skip/failed trong 7 ngày qua:**
   ```bash
   "/home/giang-adsup/Documents/Tool Media/TiktokNews/.venv/bin/python" "/home/giang-adsup/Documents/Tool Media/TiktokNews/shared/core/hermes_bridge.py" failures --days 7
   ```

3. **Soi Top 5 thắng vs Bottom 5 flop (đã lọc đúng chủ đề + đính kèm kịch bản thật + A/B delta):**
   ```bash
   "/home/giang-adsup/Documents/Tool Media/TiktokNews/.venv/bin/python" "/home/giang-adsup/Documents/Tool Media/TiktokNews/shared/core/hermes_bridge.py" channel Adsupnews
   ```

4. **Soi trực tiếp các kịch bản vừa sinh 24–48h qua để bắt lỗi viết nhạt/tả cảnh/liệt kê mốc năm:**
   ```bash
   "/home/giang-adsup/Documents/Tool Media/TiktokNews/.venv/bin/python" "/home/giang-adsup/Documents/Tool Media/TiktokNews/shared/core/hermes_bridge.py" scripts Adsupnews --limit 8
   ```

5. **Rút kinh nghiệm & gửi bản Playbook cải thiện (chế độ Bán tự động — chờ duyệt Web Hub):**
   - Đối chiếu rõ câu chữ: vì sao `top_5_winners` thắng, vì sao `bottom_5_flops` / `scripts` bị nhạt.
   - BẮT BUỘC kèm `losing_examples` (2–3 mẫu Hook/Title flop cần né) bên cạnh `winning_hooks`.
   - TUYỆT ĐỐI không viết bài học lệch chủ đề kênh và không mâu thuẫn chuẩn bản tin 50–55 giây (140–150 từ).
   ```bash
   "/home/giang-adsup/Documents/Tool Media/TiktokNews/.venv/bin/python" "/home/giang-adsup/Documents/Tool Media/TiktokNews/shared/core/hermes_bridge.py" propose Adsupnews --json '{"summary":"...","do_rules":["..."],"avoid_rules":["..."],"winning_hooks":["..."],"losing_examples":["..."],"source_advice":"...","prompt_lessons":["..."]}'
   ```

## Giới hạn an toàn bắt buộc
- **TUYỆT ĐỐI KHÔNG** sửa file code `.py`/`.tsx`, không xóa database hay sửa `.env`.
- **CHỈ** dùng `hermes_bridge.py` để đọc báo cáo và đề xuất Playbook mới, cùng với cập nhật `MEMORY.md` / skills của chính Hermes.
