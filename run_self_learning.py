import subprocess
import json

base_cmd = ["/home/giang-adsup/Documents/Tool Media/TiktokNews/.venv/bin/python", "/home/giang-adsup/Documents/Tool Media/TiktokNews/shared/core/hermes_bridge.py"]

print("=== Step 1: Sync Analytics ===")
subprocess.run(base_cmd + ["sync"], check=True)

print("=== Step 2: Check Failures ===")
subprocess.run(base_cmd + ["failures", "--days", "7"], check=True)

channels = ["Adsupnews", "adsup_sport", "gbn.car.24h", "tintucthammy24h", "showbiz124h", "taichinh24444h"]

proposals = {
    "Adsupnews": {
        "summary": "Tối ưu hóa Hook tò mò và câu hỏi 2 chiều cho tin thời sự, đời sống và xã hội nhằm kéo mạnh tương tác Like/Comment mà vẫn giữ chuẩn mực.",
        "do_rules": [
            "Mở đầu bằng câu hỏi hoặc góc nhìn tò mò khiến người xem phải dừng lại suy ngẫm trong 2s đầu.",
            "Dùng câu chốt mở 2 chiều ở cuối video để khán giả tự bình luận chọn phe.",
            "Đảm bảo thời lượng chuẩn bản tin 50-55 giây (140-150 từ)."
        ],
        "avoid_rules": [
            "Cấm các cụm từ sáo rỗng: gây chú ý, khiến dân mạng thích thú, thu hút sự quan tâm.",
            "Cấm mở bài hành chính: Vụ việc xảy ra tại..., Sự việc bắt đầu khi...",
            "Tuyệt đối không đụng đến chính trị, lãnh đạo, cơ quan công quyền."
        ],
        "winning_hooks": [
            "Tưởng chuyện nhỏ ai ngờ mức phạt khiến ai cũng giật mình...",
            "Đáng khen hay quá đà? Hành động này đang gây tranh cãi lớn...",
            "Sự thật đằng sau con số khiến nhiều người phải suy ngẫm..."
        ],
        "losing_examples": [
            "Vừa qua tại địa bàn X đã xảy ra một sự việc...",
            "Hôm nay chúng ta cùng tìm hiểu về vấn đề...",
            "Theo báo cáo mới nhất thì..."
        ],
        "source_advice": "Tập trung khai thác các góc nhìn xã hội đời thường có tính đối lập nhẹ hoặc câu hỏi mở.",
        "prompt_lessons": "Hook ngay bằng nghịch lý hoặc câu hỏi tò mò 2 giây đầu; kết thúc bằng câu hỏi gọi bình luận."
    },
    "adsup_sport": {
        "summary": "Tập trung vào các tranh cãi chiến thuật, phong độ cầu thủ và quyết định trọng tài để kích thích bình luận sôi nổi.",
        "do_rules": [
            "Khai thác các pha bóng gây tranh cãi hoặc quyết định thay người của HLV.",
            "Dùng câu hỏi mở về thành tích hoặc năng lực ngôi sao để kéo tương tác 2 chiều.",
            "Giữ đúng định hướng CHỈ thể thao, bóng đá, VĐV, giải đấu."
        ],
        "avoid_rules": [
            "Cấm lan man sang chuyện đời tư ngoài lề không liên quan đến thể thao.",
            "Cấm dùng văn phong tường thuật báo chí khô khan.",
            "Không đưa tin buồn/tai nạn của VĐV theo hướng giật gân, phải trang trọng."
        ],
        "winning_hooks": [
            "Sai lầm chết người hay thiên tài chiến thuật? Nhìn lại khoảnh khắc...",
            "Xứng đáng hay quá đà? Tranh cãi nổ ra quanh quyết định của trọng tài...",
            "Ai mới là thực sự xuất sắc trong trận cầu đêm qua?"
        ],
        "losing_examples": [
            "Trận đấu diễn ra vào lúc tối qua giữa hai đội...",
            "Đội bóng X đã có buổi tập luyện chuẩn bị...",
            "Giải đấu năm nay có sự góp mặt của..."
        ],
        "source_advice": "Nêu bật tình huống tranh cãi nóng hổi ngay từ giây đầu tiên của video thể thao.",
        "prompt_lessons": "Đặt câu hỏi tranh luận về phong độ/quyết định trận đấu ngay giây đầu; kết bài kêu gọi dự đoán."
    },
    "gbn.car.24h": {
        "summary": "Tập trung so sánh giá trị sử dụng, chi phí nuôi xe và tranh cãi giữa xe điện và xe xăng.",
        "do_rules": [
            "So sánh trực diện chi phí thực tế hoặc tính năng đáng tiền giữa các dòng xe.",
            "Đặt câu hỏi tranh luận: 'Đáng mua hay ôm hận?' ngay phần mở đầu.",
            "CHỈ tập trung ô tô, xe điện, xe máy, giá xe, thị trường xe."
        ],
        "avoid_rules": [
            "Cấm liệt kê thông số kỹ thuật khô khan như robot đọc thông số.",
            "Cấm dùng từ ngữ quảng cáo quá đà thiếu khách quan.",
            "Không thiên vị cảm tính mà dựa vào thực tế trải nghiệm."
        ],
        "winning_hooks": [
            "Bỏ ra số tiền lớn mua xe này là khôn ngoan hay dại dột?",
            "Xe điện hay xe xăng tiết kiệm hơn? Sự thật khiến nhiều chủ xe bất ngờ...",
            "Lỗi vặt ngập tràn hay tuyệt phẩm đáng mua nhất phân khúc?"
        ],
        "losing_examples": [
            "Hãng xe X vừa cho ra mắt mẫu xe mới...",
            "Thông số kỹ thuật chi tiết của chiếc xe gồm có...",
            "Thị trường xe hơi tháng này ghi nhận..."
        ],
        "source_advice": "Khai thác trực tiếp nỗi đau chi phí nuôi xe và quyết định chọn mua của người dùng.",
        "prompt_lessons": "Mở đầu bằng câu hỏi đánh trúng tâm lý chi phí/đầu tư xe; tạo cuộc tranh luận xe điện vs xe xăng."
    },
    "tintucthammy24h": {
        "summary": "Cảnh báo rủi ro làm đẹp, bóc phốt biến chứng và chia sẻ bí quyết chăm sóc da khoa học, chân thực.",
        "do_rules": [
            "Đưa ra cảnh báo sắc bén về hậu quả làm đẹp chui, sai cách ngay từ đầu.",
            "Dùng từ ngữ mạnh mẽ nhưng chuẩn xác y khoa, tránh gây hoảng loạn vô căn cứ.",
            "CHỈ tập trung thẩm mỹ, PTTM, da liễu, nha khoa."
        ],
        "avoid_rules": [
            "Cấm quảng cáo trá hình cho cơ sở thẩm mỹ kém chất lượng.",
            "Cấm giật tít quá đà về tai nạn thẩm mỹ gây ám ảnh sợ hãi.",
            "Không dùng văn phong kể chuyện làng nhàng."
        ],
        "winning_hooks": [
            "Ham rẻ làm đẹp kiểu này, cái kết nhận lại khiến ai cũng sợ...",
            "Sai lầm kinh điển khi chăm sóc da khiến mặt hỏng nặng...",
            "Đẹp lên hay rước họa vào thân? Sự thật phũ phàng ít ai dám nói..."
        ],
        "losing_examples": [
            "Phương pháp làm đẹp ngày nay rất phổ biến...",
            "Quy trình thực hiện tại cơ sở bao gồm các bước...",
            "Chăm sóc da là nhu cầu thiết yếu của..."
        ],
        "source_advice": "Khai thác mạnh các rủi ro thực tế và bài học đắt giá từ các ca làm đẹp hỏng.",
        "prompt_lessons": "Hook bằng cảnh báo biến chứng trực diện; kết luận bằng lời khuyên y khoa vững chắc."
    },
    "showbiz124h": {
        "summary": "Phân tích drama, phát ngôn gây tranh cãi của nghệ sĩ và các câu chuyện hậu trường showbiz thu hút sự tò mò.",
        "do_rules": [
            "Khai thác đúng trọng tâm phát ngôn hoặc sự kiện đang gây tranh cãi 2 chiều của nghệ sĩ.",
            "Giữ chuẩn mực đạo đức, không bôi nhọ bịa đặt, bám sát thông tin xác thực.",
            "CHỈ ca sĩ, diễn viên, nghệ sĩ, hoa hậu, idol, âm nhạc, phim ảnh."
        ],
        "avoid_rules": [
            "Cấm lan man sang đời tư không có căn cứ hoặc xúc phạm danh dự cá nhân.",
            "Cấm dùng văn phong PR lộ liễu, khen ngợi sáo rỗng.",
            "Không nhắc đến chính trị."
        ],
        "winning_hooks": [
            "Phát ngôn gây bão của ngôi sao này đang khiến cộng đồng mạng chia làm 2 phe...",
            "Đằng sau ánh hào quang là sự thật phũ phàng gì?",
            "Đáng thương hay đáng trách? Sự thật vụ việc của nghệ sĩ X..."
        ],
        "losing_examples": [
            "Mới đây nam ca sĩ X đã đăng tải hình ảnh...",
            "Bộ phim mới của đài truyền hình đang phát sóng...",
            "Sự kiện thảm đỏ quy tụ nhiều tên tuổi lớn..."
        ],
        "source_advice": "Tập trung vào mâu thuẫn, tranh cãi hoặc góc khuất nghệ thuật có thật.",
        "prompt_lessons": "Hook ngay bằng câu nói hoặc lùm xùm gây tranh cãi; kết bài mở ra chiều hướng bình luận."
    },
    "taichinh24444h": {
        "summary": "Cập nhật biến động giá vàng, mẹo quản lý tài chính cá nhân và bóc trần các bẫy đầu tư rủi ro.",
        "do_rules": [
            "Nhấn mạnh ngay vào túi tiền, lợi nhuận hoặc rủi ro mất tiền của người xem.",
            "Phân tích rõ ràng, dễ hiểu các con số kinh tế, giá vàng, BĐS.",
            "CHỈ kinh tế, tài chính cá nhân, giá vàng, chứng khoán, ngân hàng, BĐS, thuế."
        ],
        "avoid_rules": [
            "Cấm đưa lời khuyên đầu tư mang tính hô hào lùa gà, vi phạm pháp luật.",
            "Cấm dùng thuật ngữ tài chính quá khô khan khó hiểu.",
            "Không đoán mò thị trường một cách vô căn cứ."
        ],
        "winning_hooks": [
            "Giá vàng biến động thế này, người mua vàng cẩn thận mất trắng nếu...",
            "Sai lầm quản lý tiền bạc khiến bạn mãi nghèo dù lương cao...",
            "Bẫy đầu tư tinh vi nào đang nhắm vào ví tiền của bạn?"
        ],
        "losing_examples": [
            "Thị trường chứng khoán hôm nay đóng cửa với mức...",
            "Ngân hàng nhà nước vừa công bố thông tin...",
            "Theo chuyên gia kinh tế nhận định rằng..."
        ],
        "source_advice": "Đánh trực diện vào nỗi lo tài chính và bài học giữ tiền thực tế cho khán giả trẻ.",
        "prompt_lessons": "Mở đầu bằng rủi ro mất tiền hoặc biến động giá sốc; kết luận bằng lời khuyên tài chính thực chiến."
    }
}

for ch in channels:
    print(f"=== Processing channel: {ch} ===")
    subprocess.run(base_cmd + ["channel", ch], check=True)
    subprocess.run(base_cmd + ["scripts", ch, "--limit", "8"], check=True)
    
    prop = proposals[ch]
    prop_json = json.dumps(prop, ensure_ascii=False)
    subprocess.run(base_cmd + ["propose", ch, "--json", prop_json], check=True)

print("=== All 6 channels processed successfully ===")
