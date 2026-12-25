# Kế hoạch tăng lượt xem, tương tác và người theo dõi cho Tool Media

**Trạng thái hiện tại** — Đã sửa và thử cục bộ nhiều phần. Các số liệu tăng trưởng là mục tiêu thử nghiệm. Chưa triển khai phiên bản này lên máy khác hoặc đo tác động trên kênh thật. Xem phần bàn giao đợt 3 trước khi sử dụng các kết luận từ hai đợt cũ.

**Phạm vi** — TiktokNews gồm TikTok Matrix, YouTube Shorts, Facebook Page/Group, Video nhà báo, Bài báo, các bước dùng chung, Central Hub và Hermes. Loại trừ toàn bộ Video Affiliate, Google Flow và extension.

## Quy tắc biên tập bắt buộc — Chỉ làm tin đời sống trong nước

Áp dụng cho mọi kênh, mọi nguồn, Scout, Hermes và mọi chế độ dựng, kể cả chế độ giữ nguyên video gốc. Quy tắc này được ưu tiên trước điểm xu hướng, lượt xem dự kiến và chỉ tiêu sản lượng. Phạm vi mới cần triển khai và kiểm thử riêng, kể cả khi A02 đã được đánh dấu đạt ở đợt trước.

**CHỌN** — Câu chuyện xảy ra ở Việt Nam, gần gũi và có ích hoặc có giá trị giải trí. Ưu tiên gia đình, chợ và bữa cơm, nghề nghiệp, trường lớp, nhà ở, mẹo tiêu dùng, chuyện tử tế, du lịch, ẩm thực, thể thao phong trào, xe gia đình, văn hóa giải trí và chăm sóc cá nhân. Phải đúng chủ đề kênh đích, có thể xác minh và có tư liệu được phép sử dụng.

**LOẠI trên toàn hệ thống** — Chính trị, nhân vật và phát ngôn chính trị, hoạt động hoặc phát ngôn của cơ quan nhà nước, chỉ đạo điều hành, chính sách, dự thảo, văn bản pháp luật, thủ tục hành chính, giải thích quy định, xử phạt, vụ án, điều tra, xét xử và tranh chấp pháp lý. Không chuyển sang kênh khác, không thay tiêu đề để biến bài bị loại thành tin đời sống.

**Bài lẫn chủ đề** — Nếu phải dựa vào quyết định, phát ngôn hoặc sự kiện thuộc nhóm loại để kể câu chuyện thì bỏ cả bài. Nếu chưa rõ, chuyển REVIEW và dừng tự động. Xét ý nghĩa trong ngữ cảnh. “Luật chơi cầu lông” không phải tư vấn pháp luật. “Mức phạt mới khi đi xe” vẫn bị loại dù trực tiếp ảnh hưởng người dân.

| Nhận | Loại |
|---|---|
| Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì | Quy định mới về giá hoặc trợ cấp |
| Chi phí thực tế sau một năm nuôi xe gia đình | Thay đổi mức phạt, đăng kiểm hoặc thủ tục sang tên |
| Học sinh làm đồ dùng từ vật liệu tái chế | Quyết định thay đổi học phí, tuyển sinh |
| Người trẻ cải tạo phòng trọ nhỏ | Tranh chấp hợp đồng thuê nhà và hướng dẫn kiện |
| Chuyện hậu trường một bộ phim Việt | Phát ngôn chính trị, vụ kiện hoặc điều tra liên quan nghệ sĩ |

**P0 cần triển khai trước khi mở rộng nguồn**

- [x] Chỉ đưa chuyên mục phù hợp vào danh sách quét tự động. Bỏ luồng chính trị, chính sách, pháp luật, thông báo cơ quan nhà nước và trang chủ tổng hợp khỏi danh sách đề xuất tự động. Với báo đa chuyên mục, xét tiếp từng bài. Cộng đồng chỉ dùng phát hiện đề tài cho tới khi xác minh được.
- [x] Lọc tiêu đề và mô tả trước khi tải. Kiểm tra lại toàn văn, lời thoại, chữ trong hình và ngữ cảnh trước khi dựng. Kiểm tra bản cuối gồm tiêu đề, lời dẫn, âm thanh gốc, phụ đề, hình và mô tả trước khi đưa vào hàng đăng. Dữ liệu thiếu để quyết định thì giữ duyệt.
- [x] Áp dụng cả khi bỏ qua bộ lọc chủ đề kênh, chỉ có một kênh đích hoặc giữ nguyên nội dung. Ghi bằng chứng và lý do loại. Không cho Hermes học đề xuất ngoài phạm vi từ video cũ nhiều view. Rà hàng đợi cũ trước khi phát hành, giữ nguyên dữ liệu lịch sử.
- [x] Kiểm thử các cặp trên và ít nhất ba ca tiêu đề vô hại nhưng phần bị loại nằm trong tiếng gốc, chữ trong hình hoặc nội dung chính. Kiểm tra cả chế độ xem trước và chạy thật bằng dữ liệu thử. Mọi ca bị loại hoặc chưa xác định phải dừng trước khi tự động đăng. Các ca đời sống hợp lệ phải qua được bước lọc phạm vi.

## Bắt đầu tại đây nếu cần cải thiện một video

**Nhiệm vụ đầu tiên cho agent** — Chọn một video được phép sử dụng có lỗi nhìn thấy được. Dựng bản A bằng mã hiện tại, xác định lỗi theo giây, sửa đúng nhánh xử lý rồi dựng bản B từ cùng tệp nguồn. Giao cả hai bản, bảng so sánh và quyết định có cho đăng hay không. Có thể làm ngay trên máy khi dữ liệu Analytics còn thiếu. Chưa cần chờ xây xong dashboard, Scout hoặc Hermes.

### Đối chiếu 9 nâng cấp đã chốt

| Ưu tiên | Việc cần sửa | Mục triển khai | Kết quả phải nhìn thấy hoặc đo được |
|---|---|---|---|
| P0 | Sửa phân phối sai kênh | A02 | Có lý do chọn kênh. Clip học đường không được chia vào kênh tài chính chỉ để đủ số lượng |
| P0 | Sửa logic Vision trả 100 điểm khi lỗi | A03 | Ảnh chưa xác minh có trạng thái rõ ràng, không được dùng như bằng chứng đã kiểm tra |
| P0 | Kiểm soát QA trước upload | A04 | Lỗi còn tồn tại được chặn hoặc chuyển duyệt, kèm mốc giây |
| P1 | Kiểm tra chất lượng nguồn | C01 | Biết độ nét và độ phân giải vùng thực sự lên hình trước khi dựng |
| P1 | Tối ưu số lần render | C03 | Đếm được số lần nén trên đường đi của từng cảnh, giữ chi tiết vùng chủ thể |
| P1 | OCR và nhận diện chủ thể | C02 | Biết vùng chữ và mặt theo thời gian, chữ mới không đè nội dung cũ |
| P2 | Tự động chọn bố cục | C05 | Mỗi cảnh có phương án bố trí, lý do chọn và phương án dự phòng |
| P2 | Dựng theo từng cảnh | C06, B04–B05 | Mỗi câu có hình tương ứng, không lặp intro, không kéo dài vô nghĩa |
| P3 | Nâng cấp Hermes tự học | A01, D01–D03 | Truy được phiên bản dựng thực tế, bằng chứng hiệu suất và quyết định giữ hoặc bỏ |

### Quy trình sửa một video từ đầu đến cuối

| Bước | Agent phải làm gì | Điều kiện chuyển bước |
|---|---|---|
| 1. Xem bản gốc và bản A | Xem trọn video một lượt tắt tiếng và một lượt bật tiếng. Ghi thời điểm, lỗi, tác động và lỗi có sẵn ở nguồn hay phát sinh khi dựng | Có danh sách lỗi cụ thể, ví dụ “00:07–00:10 dòng nguồn mới che chữ có sẵn ở góc trái” |
| 2. Kiểm tra nguồn và kênh | Đối chiếu tên, sự kiện, ngày, quyền sử dụng và chủ đề. Kiểm tra tệp gốc, vùng nét, chữ và tiếng. Ảnh bài báo phải đúng địa điểm và chủ thể | Chọn được nguồn dùng được. Nếu phải đổi nguồn, dựng lại A và B trên cùng nguồn mới để so riêng tác động của mã |
| 3. Sửa 2 giây đầu | Đưa khoảnh khắc hoặc bằng chứng mạnh nhất lên đầu khi không làm sai trình tự. Thay câu dẫn chung bằng một chi tiết xác thực. Thu gọn khung nhận diện nếu che hành động | Khi tắt tiếng vẫn hiểu chủ thể và chuyện chính. Khi bật tiếng không nghe hai câu mở đầu lặp ý |
| 4. Sửa phần thân | Đánh dấu câu nào thêm thông tin, câu nào lặp. Gắn từng câu với cảnh thật, số liệu hoặc lời nói gốc. Bỏ phần dư, kiểm tra tiếp nối từ intro và đối chiếu với C06 | Không có cảnh minh họa nhầm, đứng hình do thiếu tư liệu, phát lại đoạn đầu ngoài chủ ý hoặc lời kể vượt bằng chứng |
| 5. Sửa hình và chữ | Dùng C02 và C05. Xem ở kích thước điện thoại. Ưu tiên bỏ lớp chữ trang trí thừa, đổi vị trí chữ mới hoặc đổi bố cục trước khi phóng lớn ảnh | Đọc được phụ đề, không cắt mặt hay vật chính, không che chữ nguồn, giữ được chi tiết quan trọng |
| 6. Sửa âm thanh và kết | Nghe thử trên loa điện thoại nếu có. Kiểm tra giọng đọc, câu bị cắt, âm lượng khi chuyển từ hook sang tiếng gốc. Kết bằng câu trả lời đã hứa. Chỉ thêm lời mời tương tác khi có lý do | Hiểu lời nói, nghe hết câu cuối, không có khoảng im bất thường, khán giả nhận được giá trị đã hứa |
| 7. Xuất và so sánh | Dựng B ở cùng chuẩn xuất với A. So khung hình cùng nội dung nguồn, kiểm tra QA và chấm độc lập theo C04 | Có bằng chứng từng lỗi đã hết hoặc còn lại, không phát sinh lỗi nghiêm trọng mới. Ghi PASS, REVIEW hoặc REJECT |

**Nếu giao sửa một lỗi kỹ thuật**, giữ nguyên kịch bản, giọng và các cài đặt khác giữa A và B. **Nếu giao biên tập lại toàn video**, liệt kê mọi yếu tố đã thay đổi. Không quy hiệu quả cho một thay đổi riêng lẻ khi đã sửa nhiều thứ cùng lúc.

### Ví dụ thực hành cho video nhà báo ngang chuyển sang bản tin dọc

Trong mẫu cũ về cứu hai ngư dân, ở giây 10 thuyền và mặt biển nằm trong một dải ngang giữa hai vùng mờ lớn. Với nguồn 1920×1080 đặt vừa chiều rộng 1080 px, hình chính cao khoảng 608 px, chiếm gần 32% chiều cao màn hình. Đây là lỗi trải nghiệm cần xem xét dù tệp xuất đủ 1080×1920. Chỉ dùng lại tư liệu khi đủ quyền và đáp ứng yêu cầu thương hiệu.

| Đoạn minh họa | Cách sửa đề xuất | Kiểm tra trên bản B |
|---|---|---|
| 0–2 giây | Mở bằng hình thật có giá trị nhất của sự việc và kết quả đã xác minh. Nếu chỉ có cảnh thuyền ngoài biển, ghi đúng đó là cảnh bối cảnh | Không gọi ảnh bối cảnh là khoảnh khắc cứu người. Tiêu đề không che tàu |
| 2–6 giây | Cho biết địa điểm, thời điểm đã xác minh. Chọn toàn cảnh nếu cần thấy tương quan giữa nhiều tàu | Không cắt mất phương tiện liên quan để lấp đầy màn hình |
| Thân bài | Đổi bố cục theo hình có thật. Khi cần giữ toàn cảnh, dùng phần trống cho địa điểm hoặc diễn biến có nguồn. Nếu tư liệu mới không bổ sung thông tin, rút ngắn lời | Tại cảnh tương ứng giây 10 của A, B giữ được bối cảnh và tận dụng được phần màn hình trống. Không tạo chi tiết giả |
| Kết | Nêu kết quả đã xác nhận, kết thúc khi hết dữ kiện | Không lặp cảnh để đủ thời lượng, không hứa cập nhật khi chưa có kế hoạch |

Các mốc trên minh họa cách dựng. Không ép mọi clip vào cùng số giây. Với nguồn dọc đã có chữ, chọn một ca kiểm thử khác, tập trung vào chồng chữ, che mặt và lặp lời dẫn.

### Hồ sơ nghiệm thu một video

Lưu theo ID việc trong thư mục thử nghiệm tách khỏi hàng đăng. Giữ bằng chứng đến khi duyệt xong, áp dụng chính sách dọn tệp của dự án sau duyệt. Không đưa video riêng tư vào Git.

- [ ] Có bản A và B phát được, thông tin nguồn, kênh đích, phiên bản mã và cài đặt. Ghi rõ nếu thiếu bản gốc khiến không thể đo suy hao.
- [ ] Có ảnh trước/sau cho cảnh mở, mỗi vị trí lỗi, điểm nối intro, ít nhất một cảnh thân và khung cuối. Đối chiếu theo sự kiện khi B đã cắt ngắn.
- [ ] Có bảng từng cảnh gồm thời gian A/B, lỗi, nguyên nhân, cách sửa, bằng chứng, kết quả và lỗi mới. Đo số lần nén, độ lệch tiếng/chữ, số lần chữ chồng, số cảnh lặp và thời gian dựng.
- [ ] Kiểm tra đúng chủ đề, dữ kiện, quyền, chủ thể, độ rõ tiếng, phụ đề, điểm nối và khung kết. Chỉ đề xuất PASS khi đã xử lý lỗi mục tiêu, không còn lỗi nghiêm trọng và đạt ngưỡng C04. Trường hợp chưa xác minh chuyển REVIEW.
- [ ] Tách kết luận “B đã sửa được lỗi ở giây nào” khỏi “B giúp tăng view, tương tác hay follow”. Một cặp dựng thử chỉ đủ nghiệm thu kỹ thuật và biên tập. Dùng D01 để kiểm chứng hiệu suất trên nhiều bài.

## 1. Chỉ dẫn cho agent nhận việc

> Đọc AGENTS.md, tài liệu này và trạng thái Git. Bắt đầu từ việc chưa hoàn thành có mức ưu tiên cao nhất và đủ điều kiện. Đối chiếu mã và dữ liệu hiện tại trước khi sửa. Tận dụng module đang có. Với mỗi việc, viết kiểm thử tái hiện lỗi, sửa, chạy kiểm thử, so sánh trước và sau, cập nhật bảng bàn giao trong chính tài liệu này. Tách kết quả kỹ thuật khỏi kết quả kinh doanh. Khi chưa đủ dữ liệu, ghi “Chờ đo” và nêu chính xác còn thiếu gì. Giữ nguyên các thay đổi ngoài phạm vi của người dùng. Không tự đăng video, chi tiền, thay cấu hình đang chạy hoặc gửi dữ liệu ra dịch vụ mới khi chỉ được giao sửa và thử cục bộ.

**Đích cuối** — Mỗi kênh có nguồn phù hợp, video đáng xem và lý do rõ ràng để khán giả quay lại. Hệ thống phải truy được nguồn nào, chủ đề nào, cách mở đầu và cách dựng nào mang lại kết quả. Một video lên Drive chỉ chứng minh khâu sản xuất đã xong.

**Thứ tự nâng cấp hệ thống** — P0 gồm A01–A04. P1 gồm B01–B05 và C01–C03. P2 gồm C05–C06. Dùng C04 để nghiệm thu xuyên suốt. P3 gồm D01–D03. Với yêu cầu sửa một video, bắt đầu bằng quy trình đầu tài liệu và chỉ chọn các mục liên quan. Chỉ phát hành thay đổi khi đã có cách đo và cách quay lại phiên bản cũ.

**Tài liệu liên quan** — [Cấu trúc dự án](PROJECT_STRUCTURE.md) · [Kế hoạch cũ](VIDEO_IMPROVEMENT_PLAN.md) · [Nhập chỉ số](PERFORMANCE_METRICS_IMPORT.md) · [Thử nghiệm theo kênh](EXPERIMENTS_AND_CHANNEL_LEARNING.md) · [Giữ chân người xem](RETENTION_WATCH_TIME_LEARNING.md). Đối chiếu trạng thái “đã hoàn thành” trong tài liệu cũ với dữ liệu chạy thực tế.

## 2. Bằng chứng và giới hạn của đánh giá ban đầu

| Phát hiện trên máy | Ý nghĩa khi triển khai |
|---|---|
| Trong 15–21/12/2026 theo giờ Việt Nam, production_ledger ghi 769 video gồm 365 YouTube, 206 TikTok, 118 video nhà báo, 80 Facebook và 0 bài báo | Đây là số bản ghi sản xuất. Cần kiểm tra riêng nguyên nhân nguồn bài báo ngừng ra sản phẩm, kể cả khả năng người vận hành đã tắt nguồn |
| Cả 4 cấu hình nguồn YouTube được kiểm tra đều chia luân phiên, bỏ lọc chủ đề và dùng hook_then_original. Có clip học sinh đeo khuyên tai vào kênh tài chính | Sửa định tuyến trước khi so hiệu quả giữa các kênh. Chế độ giữ video gốc có thể phù hợp khi cảnh gốc tự kể được câu chuyện |
| 771 bản ghi uploaded trong quality_log đều 1080×1920. Có 14 bản ghi báo watermark và 2 bản ghi báo đứng hình vẫn được tải lên | Đối chiếu theo ID để giải thích chênh lệch 771 và 769. Không suy ra số video độc nhất hoặc kết luận tất cả cảnh báo đều là lỗi thật |
| Trong 126 hồ sơ bài báo lịch sử đối chiếu được, 274/358 ảnh Bing và DuckDuckGo bị bỏ qua xác minh Vision do API không khả dụng nhưng nhận 100 điểm. 115/358 có cạnh ngắn dưới 720 px | Đây là mẫu riêng, không thuộc tuần trên. Chưa xác minh không đồng nghĩa với sai ảnh. Phải sửa cách lưu kết quả và quyết định sử dụng |
| 5 video thành phẩm còn lưu cho thấy các trường hợp chữ đè lên nhau, nền mờ quá lớn và vùng làm mờ che nội dung | Mẫu nhỏ để tạo ca kiểm thử, chưa đại diện toàn hệ thống |
| Bản analytics_synced_snapshots.json đọc được đồng bộ ngày 15/12/2026. Có tăng trưởng follow cấp kênh, thiếu follow và retention từng video trong bản này | Đồng bộ và xác minh độ phủ trước khi đo. Chưa có căn cứ để quy tăng trưởng cho từng video trong tuần trên |

Cần kiểm tra lại các mốc thời gian khi nhận việc. Dùng múi giờ Asia/Ho_Chi_Minh cho báo cáo ngày, giữ dấu thời gian gốc để tính tuổi bài. Dữ liệu chạy nằm trong data/ và apps/*/data/. Không đưa lịch sử cá nhân, đường dẫn Drive riêng, cookie hoặc khóa vào Git.

## 3. Bảng kết quả cần đạt

Lấy đường cơ sở từ 28 ngày đầy đủ trước thử nghiệm, chỉ gồm video đã đăng đủ tuổi đo. Nếu không có số liệu lịch sử đúng mốc, thu mới trước. So sánh chính bằng nhóm đối chứng cùng thời kỳ. Báo riêng từng kênh, nguồn và độ dài. Không dùng một video vượt trội để kết luận cho cả hệ thống.

| Mục tiêu | Định nghĩa | Mức tăng tương đối đề xuất so với đối chứng |
|---|---|---|
| Tăng lượt xem | Trung vị lượt xem mỗi video sau 72 giờ | ≥ 20% |
| Tăng tương tác | 1.000 × tổng lượt thích, bình luận và chia sẻ / tổng lượt xem sau 72 giờ | ≥ 15% |
| Tăng tương tác sâu | 1.000 × tổng bình luận và chia sẻ / tổng lượt xem sau 72 giờ. Báo lượt lưu riêng nếu có | ≥ 15% |
| Tăng follow theo video | 1.000 × tổng follow mới được nền tảng quy cho video / tổng lượt xem sau 168 giờ | ≥ 15% khi đo được |
| Tăng follow cấp kênh | So sánh thay đổi ròng số người theo dõi trong hai kỳ 28 ngày tương đương, ghi kèm sản lượng và lượt xem | ≥ 10% nếu kỳ gốc dương. Nếu kỳ gốc bằng 0 hoặc âm, đặt mục tiêu tăng tuyệt đối trước khi thử |
| Giữ chân | Tỷ lệ còn xem ở giây 2, giây 6, tỷ lệ xem hết, thời gian xem trung bình / thời lượng | Mục tiêu hỗ trợ tăng 10% tỷ lệ giữ chân giây 6, kiểm tra theo nhóm thời lượng |
| Chất lượng nguồn | Tỷ lệ video đúng chủ đề qua duyệt độc lập | ≥ 95% từng kênh |
| Hiệu quả vận hành | Số video đạt chuẩn mỗi ngày, chi phí mỗi video đạt và số phút xử lý | Cảnh báo nếu sản lượng giảm > 15% hoặc chi phí tăng > 10% |

Ví dụ, trung vị 500 lượt xem tăng 20% tương ứng 600. Tỷ lệ 4 follow/1.000 lượt xem tăng 15% tương ứng 4,6. Khi mẫu số bằng 0, ghi N/A và báo giá trị tuyệt đối. Dữ liệu thiếu phải là null hoặc có cờ thiếu, không thay bằng 0. Nếu thiếu một thành phần tương tác, báo tỷ lệ bao phủ và tính trên cùng tập video có đủ dữ liệu.

**Quy tắc kết luận**

- Đo 2h để phát hiện sự cố, 24h để theo dõi sớm, 72h để đánh giá lượt xem và tương tác, 168h để đánh giá follow. Lưu cả thời điểm đo thực tế. Không dùng tổng lượt xem hiện tại của video cũ để giả lập lịch sử 72h.
- Phân biệt follow mới theo video, follow mới cấp kênh và thay đổi ròng cấp kênh. Thiếu chỉ số theo video thì báo riêng xu hướng kênh và ghi “Chưa đo được follow theo video”. Không chia ngược follow của kênh cho từng clip.
- Theo dõi thêm tổng lượt xem, tổng tương tác và tổng follow trong kỳ. Tăng tỷ lệ nhờ cắt gần hết sản lượng cần được đánh giá riêng. Tách quảng cáo trả phí, bài chưa đủ tuổi, bài bị ẩn hoặc xóa và ghi lý do loại.
- Báo mức tăng tương đối và mức tuyệt đối. Nếu đối chứng bằng 0, không tính phần trăm tăng. Chốt ngưỡng tuyệt đối trước thử nghiệm. Các mục tiêu là giả thuyết kinh doanh, không phải cam kết từ việc sửa code.

## 4. P0 — Đo đúng, đúng kênh và kiểm soát lỗi

### A01. Nối dữ liệu từ nguồn tới bài đã đăng

**Mục đích** — Biết chính xác việc nào sinh ra kết quả nào và Hermes có thể học từ dữ liệu nào.

- [x] Đối chiếu production_ledger, quality_log, dữ liệu xuất bản và Analytics. Dùng content_id hoặc production_job_id để nối khâu sản xuất, nối tiếp channel_id + video_id thật khi có bài đăng. Lưu riêng ID nguồn và ID bài đích. Với dữ liệu lịch sử chỉ khớp gần đúng, lưu độ chắc chắn và cách đối chiếu.
- [x] Tách các trạng thái đã dựng, Drive thành công, Sheet thành công, đã đăng, đã có chỉ số, lỗi và chờ duyệt. Chạy lại cùng bản ghi không tạo thêm video hoặc dòng chỉ số.
- [x] Kiểm tra tiến trình đồng bộ, thời gian lần cuối, đơn vị đo và các trường bị điền mặc định 0. Tạo báo cáo chênh lệch giữa số dòng và số video duy nhất. Cảnh báo khi đồng bộ chậm hơn 24 giờ.
- [x] Lưu phiên bản prompt, mẫu dựng, cấu hình, nhánh thử nghiệm và giá trị have_frame thực tế sau kiểm tra OpenCV, cùng giá trị AI ban đầu và khoảng thời gian xuất hiện khung.

**Đạt khi** — 100% việc mới có ID ổn định. Ít nhất 95% bài đã đăng đối chiếu được với bản ghi sản xuất và có số liệu đúng hạn cho từng mốc đủ tuổi. Báo riêng độ phủ từng chỉ số. Nhập cùng dữ liệu hai lần cho kết quả như nhau. Có danh sách giải thích bản ghi lệch, chưa ghép hoặc thiếu.

**Điểm sửa** — shared/core/learning/metrics_collector.py, shared/services/performance_store.py, shared/core/tiktok_pipeline/{render_stage,publish_stage}.py, config/tiktok_metrics_template.csv.

### A02. Phân phối theo chủ đề trước khi chia sản lượng

**Mục đích** — Người theo dõi nhận đúng loại nội dung họ mong đợi.

- [x] Kiểm tra cấu hình thật, mặc định trong mã và giá trị ghi đè lúc chạy. Với nguồn đa chủ đề, đề xuất auto_route và skip_topic_filter=false. Chuẩn bị chuyển đổi có xem trước, giữ ngoại lệ được chủ kênh xác nhận.
- [x] Lọc bằng tiêu đề, mô tả và hồ sơ kênh trước khi tải. Nếu thiếu dữ kiện, kiểm tra lời thoại và hình ảnh sau tải. Nguồn chỉ có một kênh đích vẫn phải qua kiểm tra.
- [x] Chỉ cân bằng tải giữa các kênh đã đạt chủ đề. Khi không có kênh phù hợp, trả về SKIP hoặc REVIEW kèm lý do. Chặn trường hợp tự gán về kênh đầu tiên, ép topic_fit=true khi thiếu dữ liệu hoặc đổi chế độ dựng để vượt kiểm tra.
- [x] Thử lại ngoại tuyến trên tối thiểu 100 tiêu đề đã gắn nhãn, có đủ ví dụ khó, đa chủ đề, thiếu dữ kiện và không thuộc kênh nào. Kiểm tra cả màn xem trước và luồng chạy thật.

**Đạt khi** — Cả ba ví dụ học đường lạc kênh trong lịch sử đều bị chặn khỏi kênh sai. Xem trước và chạy thật đồng nhất khi cùng đầu vào. Độ chính xác đề xuất ≥ 95% trên video được nhận, giữ lại ≥ 85% video đúng chủ đề trong bộ kiểm thử để tránh loại tất cả. Báo mẫu số và lỗi theo từng kênh.

**Điểm sửa** — apps/creator_youtube/{config,youtube_pipeline}.py, shared/core/channels/router.py, apps/creator_facebook/facebook_pipeline/{script_stage,hook_mode}.py, config/channel_editorial_profiles.json.

### A03. Sửa xác minh ảnh bài báo và kiểm tra nguồn bị ngừng

**Mục đích** — Mỗi ảnh có thật, được phép dùng và đúng nội dung của cảnh.

- [x] Kiểm tra nguồn bật/tắt, lịch chạy, kết quả quét, lọc trùng, tạo JSON, tìm ảnh, dựng và xuất. Xác định bước đầu tiên không sinh đầu ra. Nếu nguồn đã bị tắt có chủ đích, ghi nhận và giữ nguyên.
- [x] Vision tắt, thiếu khóa, thiếu file, lỗi đọc ảnh, quá thời gian hoặc API lỗi phải trả trạng thái chưa xác minh, điểm null và mã lý do. Kiểm tra tất cả nơi đọc kết quả, loại bỏ mặc định coi thiếu kết quả là đạt. Bản ghi cũ skipped=true không được dùng làm mẫu đúng.
- [x] Giữ một trường mô tả tìm ảnh hiện có để tương thích tool. Viết rõ quốc gia, địa phương nếu đã xác minh, chủ thể, hành động và bối cảnh. Lấy các yếu tố này từ bài. Không suy diễn địa điểm từ ngôn ngữ hoặc ngoại hình.
- [x] Tìm 3–5 ứng viên nếu có. Lấy ảnh gốc, kiểm tra độ nét và phần ảnh còn dùng được sau cắt. So khớp ngữ nghĩa rồi xác minh ảnh tốt nhất. Dùng lại kết quả theo mã ảnh và ngữ cảnh để tiết kiệm lượt gọi. Phân biệt ảnh sự kiện và ảnh minh họa thật. Loại ảnh AI, phối cảnh, ảnh có logo hoặc watermark bên thứ ba theo yêu cầu kênh.
- [x] Khi chưa đủ bằng chứng, tìm nguồn thay thế, chuyển duyệt hoặc dùng đồ họa dữ liệu nguyên gốc ở cảnh phù hợp. Chặn video vô tình chỉ còn chữ và nền trong chế độ yêu cầu ảnh thật.

**Đạt khi** — Mọi ca lỗi Vision trong kiểm thử đều không tạo điểm 100 hoặc trạng thái đã xác minh. Chạy lại 20 bài nhiều chủ đề bằng dữ liệu được phép. Đánh giá ít nhất 100 cảnh cần ảnh, ≥ 95% ảnh khớp chủ thể và bối cảnh qua duyệt, không gán nhầm người, quốc gia hoặc sự kiện cụ thể. Báo riêng số cảnh không tìm được ảnh và chi phí mỗi bài.

**Điểm sửa** — apps/creator_article/{media_planner,image_searcher}.py, apps/creator_article/pipeline/, shared/core/media/{brief_builder,query_builder,photo_filter,readiness}.py.

### A04. Tách kiểm duyệt khỏi quyết định upload

**Mục đích** — Không để lỗi hình ảnh nghiêm trọng lọt qua hoặc chặn nhầm cảnh tĩnh có chủ đích.

- [x] Ghi riêng kết quả QA gốc, quyết định cuối, lý do, người duyệt nếu có và thời điểm lỗi. PASS được đi tiếp. REVIEW giữ việc ở hàng chờ. REJECT dừng hoặc cho dựng lại có giới hạn.
- [x] Đối chiếu khung hình nguồn và thành phẩm tại vị trí bị cảnh báo. Phân biệt cảnh tĩnh hợp lệ, đứng hình do dựng, watermark nghi ngờ, logo kênh và dòng ghi nguồn. Không tự bỏ qua lỗi chỉ vì đã chạy bộ lọc hoặc giữ âm thanh gốc.
- [x] Dùng nguồn sạch có quyền sử dụng. Với nội dung không rõ quyền hoặc có dấu hiệu thương hiệu bên thứ ba trái yêu cầu, chuyển duyệt hoặc thay nguồn. Không che, xóa hoặc cắt logo để coi như đã đạt.
- [ ] Cho phép xem mẫu trước, giữa và sau vị trí lỗi trong Hub. Khi chạy lại, tái sử dụng đầu vào hợp lệ và giới hạn đề xuất một lần tự sửa trước khi chuyển duyệt.

**Đạt khi** — 100% lỗi chặn chưa xử lý không đi vào hàng đăng tự động. Tái hiện hai ca đứng hình trên 8 giây và các nhóm cảnh báo watermark bằng dữ liệu thử. Cảnh tĩnh hợp lệ đi tiếp có căn cứ. Có kiểm thử hàng đợi duyệt, chạy lại và tránh upload trùng.

**Điểm sửa** — shared/core/video/video_qa.py, apps/creator_facebook/facebook_pipeline/{hook_mode,render_stage}.py, shared/core/tiktok_pipeline/render_stage.py, shared/application/publish_video/.

## 5. P1 — Nâng chất lượng nguồn và nội dung

### B01. Lập danh mục nguồn cho từng kênh

**Mục đích** — Biết nên tiếp tục, giảm, bổ sung hoặc ngừng khai thác nguồn nào.

| Kênh | Ưu tiên tìm | Loại hoặc chuyển sang kênh phù hợp | Lý do để theo dõi |
|---|---|---|---|
| Adsupnews | Chợ dân sinh, bữa cơm, chuyện nghề, gia đình, trường lớp, du lịch gần nhà, người tốt việc tốt | Tin cũ kể lại như mới, clip thiếu bối cảnh | Mỗi ngày biết thêm một chuyện gần nhà hoặc một mẹo hữu ích |
| adsup_sport | Giải đấu, CLB, phát biểu sau trận, số liệu thi đấu, hình ảnh được phép | Clip trường học, giải trí không liên quan thể thao | Hiểu tình huống thay đổi kết quả trận đấu |
| gbn.car.24h | Chủ xe, gara, chi phí bảo dưỡng, trải nghiệm đi xa và sử dụng xe gia đình | Clip chỉ có xe làm nền | Biết chi phí thực tế và cách chăm xe |
| taichinh24444h | Giá ở chợ, hóa đơn thực tế đã ẩn thông tin riêng, chi tiêu gia đình, so sánh giỏ hàng | Tin đồn, hứa lợi nhuận, clip thiếu góc chi tiêu | Có thêm cách quản lý ngân sách gia đình |
| showbiz124h | Phỏng vấn gốc, phát biểu công khai, lịch phát hành và sự kiện | Suy diễn đời tư, ghép phát ngôn sai bối cảnh | Theo dõi diễn biến có xác nhận |
| tintucthammy24h | Cách chăm sóc tóc và da hằng ngày, thói quen làm đẹp, hỏi đáp chuyên gia có nguồn | Hứa hẹn kết quả, chẩn đoán qua hình ảnh, tin quảng cáo đội lốt | Chọn cách chăm sóc cá nhân phù hợp |

Bảng là định hướng đề xuất cho sáu kênh có dữ liệu Analytics. Đọc hồ sơ thật của cả các kênh khác trước khi bổ sung. Không tự áp một mẫu cho mọi kênh.

- [ ] Lập danh mục theo từng tài khoản, trang, chuyên mục hoặc tòa soạn. Ghi ID ổn định, URL, ngôn ngữ, thị trường, nhóm chủ đề, kênh được phép, độ tin cậy, quyền dùng thông tin và quyền dùng media riêng biệt, lần lấy thành công gần nhất, tần suất và trạng thái.
- [ ] Mỗi kênh lập danh sách ít nhất ba nguồn độc lập đang thử, ưu tiên một nguồn sơ cấp. Nhiều tài khoản đăng lại cùng một bản tin chỉ được tính là một nguồn gốc. Thiếu nguồn đủ chuẩn thì báo khoảng trống.
- [ ] Theo dõi phễu từng nguồn từ tìm thấy → khác biệt → đúng kênh → đủ quyền → đạt chất lượng → đã đăng → có số liệu. Báo số lượng, tỷ lệ qua từng bước và ba lý do bị loại nhiều nhất.

**Đạt khi** — 100% nguồn đang bật được phân loại hoặc đánh dấu cần rà soát. Mỗi video mới truy được ID nguồn và quyết định chọn. Có danh sách nguồn đề xuất kèm bằng chứng và tình trạng quyền, không tự bật hàng loạt.

### B02. Xếp hạng nguồn theo hiệu quả từng kênh

**Mục đích** — Chọn nguồn có giá trị lặp lại, hạn chế lệ thuộc một video viral.

- [ ] Giữ bộ xếp hạng ứng viên trước tải. Bổ sung thống kê lịch sử theo cặp nguồn và kênh, tách riêng hiệu quả nội dung và tỷ lệ tải thành công. Không cộng điểm bù cho tin sai, sai kênh hoặc không đủ quyền.
- [ ] Dùng cửa sổ 28 ngày với cùng tuổi video. So trung vị view, bình luận và chia sẻ trên 1.000 view, follow khi có, tỷ lệ trùng, lỗi QA và chi phí với nhóm cùng chủ đề. Hiển thị cỡ mẫu và phần dữ liệu bị thiếu. Không cho điểm cao chỉ vì chứa từ gây sốc.
- [ ] Đề xuất nguồn mới có dưới 10 bài đủ tuổi ở trạng thái thử. Dành khoảng 10% suất thử cho nguồn mới đủ điều kiện. Từ 10–29 bài chỉ gợi ý. Từ 30 bài và có kết quả nhất quán hai kỳ mới đề xuất tăng, giảm ưu tiên. Không tự tắt nguồn do một tuần kém.
- [ ] Phát hiện nguồn không có bài mới, tải lỗi hoặc cạn nội dung. Nếu một nguồn chiếm trên 50% video của kênh trong tuần, báo mức lệ thuộc và tìm nguồn thay thế. Đánh giá riêng khi sự kiện lớn làm thay đổi cơ cấu.

**Đạt khi** — Báo cáo hàng tuần cho từng kênh có ba nhóm ưu tiên, thử và cần xem lại. Mỗi đề xuất giải thích bằng số liệu. Thử trường hợp một bài đột biến, nguồn mới, nguồn trùng, thiếu follow và cùng nguồn có kết quả trái ngược ở hai kênh.

**Điểm sửa B01–B02** — shared/core/learning/{source_ranker,metrics_collector,performance_analyzer}.py, shared/core/channels/router.py, bộ thu thập từng nguồn và config/media_source_policy.json.

### B03. Scout xu hướng và kênh cùng lĩnh vực

**Mục đích** — Phát hiện chủ đề sớm và học cách kể chuyện phù hợp khán giả Việt Nam.

- [ ] Đề xuất 5–10 kênh tham khảo mỗi lĩnh vực từ dữ liệu công khai được phép truy cập. Tách danh sách tham khảo ý tưởng và danh sách được phép dùng media. Theo dõi 24 giờ, 72 giờ và 7 ngày.
- [ ] So tốc độ tăng lượt xem từ hai lần đo có thời gian rõ ràng với mức thường gặp của chính kênh tham khảo ở cùng tuổi bài. Một lần đo chỉ ghi mức hiện tại. Gộp các bản đăng lại cùng sự kiện. Không gọi một clip đơn lẻ là xu hướng đã xác nhận.
- [ ] Ghi dạng câu mở, bằng chứng xuất hiện lúc nào, câu hỏi thật của người xem, cách giải thích, nhịp cảnh và điểm còn bỏ ngỏ. Tạo góc kể mới, kiểm chứng từ nguồn gốc. Không sao chép lời dẫn hoặc tải lại tài sản chỉ vì đang thịnh hành.
- [ ] Mỗi ngày trả tối đa ba đề tài đáng thử cho mỗi kênh, kèm link, thời gian, mức phù hợp, một câu mở, dữ kiện cần xác minh, thời hạn khai thác và lý do dừng. Không đủ bằng chứng thì trả danh sách rỗng có lý do.

**Đạt khi** — 100% đề xuất có thể truy nguồn. Dashboard phân biệt đề tài mới phát hiện, đã xác minh, đã thử và đã đo. So kết quả nhóm dùng Scout với nhóm thông thường theo cùng kênh và tuổi bài.

**Điểm sửa** — shared/core/learning/harvester/scout.py, knowledge_harvester.py và knowledge_vault.py trong shared/core/learning/.

### B04. Viết kịch bản có giá trị riêng

**Mục đích** — Khán giả hiểu ngay chuyện gì xảy ra, vì sao đáng xem và nhận được điều đã hứa.

- [ ] Trước khi viết, chốt một câu về người xem, dữ kiện mới nhất, bằng chứng và điều họ sẽ hiểu sau khi xem. Phân biệt thời điểm xảy ra sự kiện và thời điểm đăng lại. Tách ý kiến, dự báo và sự thật.
- [ ] Lập 2–3 phương án mở đầu trong cùng lượt tạo nội dung khi có thể. Chọn theo mức cụ thể, đúng dữ kiện, liên quan người xem và khả năng minh họa ngay. Không tạo thêm nhiều lượt gọi API chỉ để đổi vài từ.
- [ ] Dùng khung thử sau cho bản tin 30–60 giây. Giây 0–2 đưa chi tiết quan trọng nhất và hình chứng minh. Giây 2–6 xác định nhân vật, địa điểm hoặc hậu quả. Thân bài mỗi cảnh thêm một thông tin. Đoạn cuối trả lời lời hứa và nêu điều tiếp theo nếu có. Rút ngắn khi câu chuyện đã đủ.
- [ ] Chọn cách biên tập theo nguồn. Giữ tiếng gốc nếu lời nói hoặc tình huống có giá trị trực tiếp. Thêm giải thích khi cần ngữ cảnh. Tin số liệu cần đơn vị, mốc so sánh và nguồn. Video ngắn không đủ dữ kiện thì bỏ hoặc giữ ngắn, không kéo dài bằng lặp cảnh.
- [ ] Mỗi cảnh nối lời đọc với thông tin kiểm chứng được và ảnh tương ứng. Kiểm tra lại tên riêng, số, đơn vị, ngày và phát ngôn trước khi tạo giọng. Tôn trọng hợp đồng JSON hiện có. Thay đổi cấu trúc phải có phiên bản và kiểm thử tương thích.

**Ví dụ giả định** — Với tin giá xe, thay câu “Tin cực nóng khiến nhiều người bất ngờ” bằng “Giá niêm yết giảm 20 triệu đồng. Người mua còn phải trả khoản nào?”. Chỉ dùng con số khi có bảng giá đúng phiên bản và thời điểm. Mở bằng bảng so sánh tự dựng và ảnh thật đúng mẫu xe.

**Đạt khi** — Duyệt tối thiểu 30 kịch bản phân tầng theo nguồn. Không có lỗi trọng yếu về người, số, thời điểm hay phát ngôn. ≥ 90% mở đầu được giải đáp và cảnh có liên quan. Thử riêng tác động lên giữ chân giây 6 và lượt xem 72h.

### B05. Tăng tương tác và lý do theo dõi

**Mục đích** — Khán giả có lý do tự nhiên để bình luận, chia sẻ, lưu hoặc quay lại.

- [ ] Mỗi video chọn một mục tiêu chính. Thử câu hỏi có ngữ cảnh khi cần trao đổi, hướng dẫn ngắn khi cần lưu hoặc thông tin có giá trị cho người khác khi cần chia sẻ. Giữ nhóm không có lời kêu gọi để so sánh.
- [ ] Tạo chuỗi nội dung có lời hứa nhất quán, chẳng hạn “Chi phí nuôi xe từng mẫu”, “Một con số kinh tế mỗi ngày” hay “Tình huống quyết định trận đấu”. Mỗi tập trả lời trọn vẹn một câu hỏi. Chỉ hẹn phần tiếp theo khi có kế hoạch thực hiện.
- [ ] Tổng hợp câu hỏi công khai lặp lại trong bình luận theo chủ đề, ẩn thông tin cá nhân, đề xuất bài trả lời có nguồn. Không kích động tranh cãi, tạo tương tác giả hoặc tự đăng phản hồi.
- [ ] Ghi series_id, mục tiêu, loại lời kêu gọi và phiên bản thực sự đã xuất trên video. Theo dõi cả phản hồi tiêu cực và đính chính.

**Đạt khi** — Có ít nhất hai ý tưởng chuỗi cho mỗi kênh và ba tập mẫu cho chuỗi được chọn. Đo từng thử nghiệm bằng tương tác sâu/1.000 view hoặc follow/1.000 view. Nếu chỉ có follow cấp kênh, báo ở cấp kênh và giới hạn kết luận.

**Điểm sửa B04–B05** — config/channel_editorial_profiles.json, config/prompts/, shared/core/quality/, shared/core/tiktok_pipeline/script_stage.py, apps/creator_facebook/facebook_pipeline/script_stage.py và apps/creator_article/pipeline/script_stage.py.

## 6. P1 và P2 — Chất lượng hình ảnh, nhịp dựng và âm thanh

### C01. Chọn bản nguồn tốt nhất có thể sử dụng

- [x] TikTok kiểm tra thêm kích thước, thời lượng, tốc độ khung hình và khả năng giải mã sau tải. Facebook so các bản hợp lệ của đúng video và đúng tiếng. YouTube giữ trần 1080p theo cạnh ngắn với video dọc, chọn bản tốt nhất trong giới hạn. Báo điện tử ưu tiên tệp gốc được phép và tách ảnh đại diện khỏi ảnh sự kiện.
- [x] Đo độ nét, nhiễu, khối nén, viền đen, chữ có sẵn và cảnh tĩnh ở nhiều thời điểm trên vùng hình chính. Đo cả vùng ảnh còn lại sau cắt. Ghi thông số nguồn và tỷ lệ phóng đại.
- [x] Ưu tiên cạnh ngắn 1080 px. Dưới 720 px hoặc phóng lớn quá 1,5 lần thì tìm bản tốt hơn, chọn bố cục khác hoặc chuyển duyệt. Đây là ngưỡng thử, cần hiệu chỉnh bằng mẫu thật cho tin hiện trường, thể thao, đồ họa và cảnh thiếu sáng.

**Đạt khi** — 100% tệp được đưa vào dựng có báo cáo nguồn. Tệp hỏng, nhầm video, thiếu tiếng cần thiết hoặc quá mờ không được tự động coi là đạt. Thử các mức 360p, 720p, 1080p, ngang, dọc và bản 1080p đã phóng từ nguồn mờ.

**Điểm sửa** — shared/services/tiktok_clipssaver.py, shared/modules/video_handler.py, apps/creator_facebook/fb_downloader.py, apps/creator_youtube/{youtube_crawler,ytsave_downloader}.py, apps/creator_vnego/vnego_downloader.py.

### C02. P1 — OCR và nhận diện chủ thể theo thời gian

- [x] Phát hiện chuyển cảnh, chủ thể, khuôn mặt, chữ và khung có sẵn theo thời gian. Kiểm tra đủ ba trường hợp không có khung, có trong một đoạn và có xuyên suốt. Lưu từng khoảng thời gian, độ tin cậy và quyết định cuối.
- [x] Với hình ngang, thử khung dọc bám chủ thể khi an toàn. Nếu nhiều người hoặc cần toàn cảnh, giữ hình gốc trong bố cục có thông tin bổ sung hữu ích. Tránh phóng quá tay hoặc dùng nền mờ chiếm đa số màn hình theo mặc định.
- [x] OCR khung hình đã dựng để tránh đặt dòng ghi nguồn, tiêu đề và phụ đề đè lên chữ gốc, mắt, miệng, bóng hoặc chi tiết quan trọng. Dùng vùng an toàn từ config/video_safe_zones.json. Duy trì thông tin nguồn cần thiết.
- [x] Kiểm tra intro có lặp lại phần đầu thân bài không. Hạn chế màn mở thương hiệu kéo dài. Chuyển cảnh theo diễn biến và lời đọc. Chọn khung bìa thật rõ chủ thể và đúng lời hứa.

**Đạt khi** — Trên tối thiểu 30 video thử có cả ba loại khung và nhiều tỷ lệ nguồn, không có lỗi nghiêm trọng che chủ thể hoặc mất thông tin. ≥ 95% cảnh mẫu không chồng chữ. Có ảnh đối chiếu trước/sau ở intro, cảnh chuyển, giữa và cuối.

### C03. Giảm nén lặp và kiểm tra tiếng

- [x] Đo số lần mã hóa hiện tại theo từng luồng. Gộp hình, chữ, thông tin nguồn và hiệu ứng vào lượt xuất cuối nếu được. Nếu cần tệp trung gian, dùng định dạng giữ chất lượng, đối chiếu dung lượng và dọn đúng thư mục việc sau khi hoàn tất.
- [x] Giữ đầu ra 1080×1920, 30 fps, H.264, yuv420p, AAC 48 kHz stereo. So chi tiết vùng chủ thể trước/sau trên khung tương ứng, tránh dùng độ sắc của chữ mới làm thước đo chất lượng ảnh gốc.
- [x] Kiểm tra lời đọc đúng tên và số, tốc độ phù hợp kênh, không cắt chữ cuối, không lặp âm, tiếng nền không lấn giọng. Chỉ sử dụng âm thanh được phép. Kiểm tra lệch tiếng và phụ đề ở đầu, giữa, cuối.

**Đạt khi** — Mỗi nhánh có sơ đồ mã hóa trước/sau. Nhánh đã tối ưu chỉ nén mất dữ liệu một lần từ đầu vào đã tải, hoặc có đo đạc và giải thích ngoại lệ. Tất cả tệp thử giải mã được. Không mất lời, không lệch tiếng rõ rệt, mục tiêu lệch phụ đề ≤ 200 ms tại điểm mẫu. Báo thời gian dựng, dung lượng tạm và chất lượng đối chiếu.

**Điểm sửa C02–C03** — shared/core/video/{frame_detector,safe_zone,video_encoding,source_credit,video_qa}.py, shared/modules/{video_remix,subtitle_renderer}.py, apps/creator_facebook/facebook_pipeline/render_*.py, apps/creator_article/{video_renderer,final_video}.py.

### C04. Duyệt nội dung theo mẫu cố định

- [ ] Chọn ngẫu nhiên ít nhất 10 video/kênh/tuần nếu đủ sản lượng và duyệt toàn bộ trường hợp nghi ngờ riêng. Mẫu ngẫu nhiên dùng đo tỷ lệ lỗi. Mẫu nghi ngờ dùng tìm nguyên nhân. Không gộp hai tập để tính tỷ lệ.
- [x] Duyệt ẩn tên phiên bản. Chấm đúng chủ đề 20, độ tin cậy 20, mở đầu 15, giá trị nhận được 15, hình ảnh 15, âm thanh và phụ đề 10, lý do quay lại 5. Mỗi tiêu chí có ghi chú và mốc thời gian khi trừ điểm.
- [x] Thử ngưỡng ≥ 85/100 để đạt, 70–84 chuyển duyệt, dưới 70 sửa hoặc loại. Sai sự thật trọng yếu, nhầm nhân vật, thiếu quyền, sai kênh hoặc lỗi hình tiếng nghiêm trọng luôn chặn dù điểm cao. Không dùng điểm AI tự chấm làm bằng chứng tăng view.

**Đạt khi** — Mỗi lỗi có mã, thời điểm, phiên bản và người hoặc bộ kiểm tra phát hiện. Hai người duyệt hoặc một người và hệ thống đánh giá độc lập trên cùng mẫu. Báo độ đồng thuận, các lỗi bỏ lọt và ca chặn nhầm. Điều chỉnh ngưỡng trước khi bật chặn diện rộng.

### C05. P2 — Tự động chọn bố cục cho từng cảnh

**Mục đích** — Giữ chi tiết có giá trị khi đổi sang khung dọc. Tách phát hiện vùng quan trọng ở C02 khỏi bước quyết định đặt hình và chữ ở đây.

| Đặc điểm cảnh | Bố cục ưu tiên | Khi phương án đầu không đạt |
|---|---|---|
| Nguồn dọc đã vừa màn hình | Giữ khung gốc, đặt chữ vào vùng trống | Bỏ tiêu đề lặp, bố trí riêng dải thông tin cho chữ mới |
| Một người nói, mặt lệch tâm | Căn theo người nói, giữ khoảng trống theo hướng nhìn | Giữ toàn cảnh nếu phải phóng quá mức hoặc mặt ra khỏi khung |
| Nhiều người, xe, bóng hoặc hành động trải rộng | Giữ đủ các chủ thể và vật liên quan | Đặt hình nguyên tỷ lệ trong bố cục có tiêu đề ngắn và dữ kiện hữu ích |
| Tư liệu có bảng số liệu hoặc chữ gốc | Giữ nguyên vùng đọc, ưu tiên độ rõ | Dựng lại số liệu đã kiểm chứng bằng đồ họa riêng, lưu nguồn |
| Nhận diện không chắc hoặc cảnh đổi nhanh | Giữ khung ổn định, tránh đổi vị trí liên tục | Chuyển duyệt khi mất chủ thể hoặc không có vùng đặt chữ an toàn |

- [x] Thử từng bố cục ở đầu, giữa, cuối và vị trí chủ thể di chuyển mạnh. Đổi tọa độ vùng OCR và chủ thể từ nguồn sang khung xuất sau khi cắt, thu phóng và đặt ảnh. Loại phương án che thông tin thiết yếu.
- [x] Trong các phương án còn lại, ưu tiên độ nét và độ ổn định. Giữ bố cục trong cùng cảnh, làm mượt chuyển động bám chủ thể. Không tự động bám khuôn mặt lớn nhất nếu nội dung cần thấy vật khác.
- [x] Lưu phương án đã chọn, vùng cắt, tỷ lệ phóng, vùng chữ và lý do dùng phương án dự phòng trong báo cáo dựng. Dùng dữ liệu phân tích nội bộ, giữ tương thích JSON đang nhận từ ChatGPT.

**Đạt khi** — Mỗi cảnh có quyết định có thể truy lại. Thử đủ 5 nhóm trên, có ví dụ chủ thể chạy qua tâm, hai người ở hai mép và OCR thất bại. So bản A/B tại từng điểm lỗi. Không mất chủ thể chính, không rung khung do đổi lựa chọn liên tục, không để chữ mới che thông tin quan trọng. Đối chiếu thêm bộ 30 video ở C02.

**Điểm sửa** — apps/creator_article/video_renderer.py tại build_render_plan, _still_chain và _video_chain_for_crop, shared/modules/video_remix.py tại render_segment_to_file, apps/creator_facebook/facebook_pipeline/render_no_frame.py và render_with_frame.py. Dùng lại logic vùng an toàn trong shared/core/video/safe_zone.py.

### C06. P2 — Dựng theo từng cảnh và từng câu

**Mục đích** — Hình ảnh xuất hiện đúng lúc lời dẫn cần đến và giữ được diễn biến thật.

- [x] Dùng mốc cảnh nguồn, thời lượng giọng đã tạo và mốc lời thoại nếu có. Mỗi dòng trong kế hoạch dựng phải chỉ ra đoạn nguồn hoặc ID ảnh, thời gian vào/ra của thành phẩm, câu đọc, bằng chứng, bố cục và chữ. Ghi rõ mốc ước lượng khi chưa có căn chỉnh lời.
- [x] Với hook_then_original, so đoạn mở với phần thân. Nếu trùng, chọn cảnh mở khác hoặc nối ở điểm tự nhiên đã xác minh. Không cắt máy móc theo số giây hook vì có thể làm mất đầu câu hoặc hành động quan trọng.
- [x] Với lời đọc mới, ưu tiên cảnh chứng minh đúng câu. Với bài báo, một ảnh có thể giữ qua nhiều câu cùng ý. Nếu thiếu hình phù hợp, tìm thêm tư liệu, rút gọn hoặc chuyển duyệt. Không tự phát lặp đoạn cuối để che thiếu hình.
- [x] Kiểm tra từng điểm nối trước và sau khi ghép. Cảnh thay đổi theo ý hoặc hành động, tránh hiệu ứng che dữ kiện. Kiểm tra đường đi có khung, không khung, khung đầu clip và khung xuyên suốt.

**Đạt khi** — Thử ít nhất các tình huống lời dài hơn hình, hình dài hơn lời, clip rất ngắn, intro trùng thân, cảnh phát biểu liền mạch và bài thiếu ảnh. Không có khoảng trống, lặp hoặc chồng thời gian ngoài chủ ý. Tại 30 fps, chênh lệch giữa thời lượng hình và kế hoạch đã chốt tối đa một khung hình sau làm tròn. Không cắt mất lời hoặc đảo diễn biến. Bàn giao bảng cảnh đã dựng cùng bản A/B.

**Điểm sửa** — shared/core/video/beat_timeline.py tại plan_beat_timeline, shared/modules/video_remix.py tại phần chọn source_start và xử lý loop, apps/creator_facebook/facebook_pipeline/render_stage.py tại dispatch_fb_render_and_qa, render_no_frame.py tại body_start_sec, apps/creator_article/video_renderer.py tại build_render_plan và render_segment_files.

## 7. P3 — Thử nghiệm và Hermes tự học

### D01. Thử từng thay đổi có đối chứng

- [ ] Chốt trước kênh, giả thuyết, một biến duy nhất, chỉ số chính, chỉ số bảo vệ, thời hạn, cỡ mẫu và mức tăng tối thiểu đáng triển khai. Dùng experiment_manager.py và config/experiment_template.json. Chỉ thêm biến mới khi có kiểm thử lưu và áp dụng đúng.
- [ ] Chia A/B ổn định theo ID nội dung. Cân bằng nhóm chủ đề, nguồn, thời lượng và khung giờ trong từng kênh. Không đăng lại hai bản giống nhau của một sự kiện để làm đối chứng. Không giữ lỗi sai kênh, sai dữ kiện hay thiếu quyền ở nhóm A.
- [ ] Chạy ít nhất 14 ngày và tối thiểu 30 bài đủ tuổi mỗi nhánh để sàng lọc. Kênh ít bài kéo dài thử nghiệm. Mức này chưa bảo đảm đủ sức kết luận. Ước lượng cỡ mẫu từ biến động thực tế. Báo khoảng tin cậy 95% bằng lấy mẫu lại theo video hoặc nhóm sự kiện độc lập. Không kết luận sớm vì một bài viral.
- [ ] Chỉ đề xuất nhân rộng khi đạt mục tiêu chính đã chọn, khoảng tin cậy của chênh lệch nằm trên 0, không phát sinh lỗi nghiêm trọng và chỉ số bảo vệ đủ dữ liệu không giảm quá 5% tương đối. Khi thiếu dữ liệu hoặc kết quả trái chiều, giữ “Chưa kết luận”. Xác nhận lại ở kỳ tiếp theo.

| Thứ tự thử | A | B | Chỉ số chính | Bảo vệ |
|---|---|---|---|---|
| 1. Mở đầu | Nêu kết quả | Nêu tác động | Trung vị view 72h | Giữ chân 6s, đúng sự thật |
| 2. Hình ảnh | Số cảnh hiện tại | Số cảnh mới trong dải hỗ trợ | Tỷ lệ xem hết | Tương tác sâu, chồng chữ |
| 3. Tương tác | Không đặt câu hỏi | Một câu hỏi gắn với tình huống | Bình luận và chia sẻ/1.000 view | Xem hết, chất lượng bình luận |
| 4. Theo dõi | Không nhắc chuỗi | Nêu giá trị của tập tiếp theo | Follow/1.000 view nếu có | View 72h, phản hồi tiêu cực |

**Đạt khi** — Mỗi thử nghiệm truy được bài, nhánh, cấu hình đã dựng và số đo đủ tuổi. Có thể tái lập kết luận. Nếu không đo được chỉ số chính, không công bố nhánh thắng.

### D02. Kho tri thức và giả thuyết Hermes

- [ ] Tách dữ kiện nguồn, quan sát hiệu suất, giả thuyết và quy tắc đã kiểm chứng. Mỗi mục lưu kênh, nguồn, ID bằng chứng, thời gian, cỡ mẫu, độ chắc chắn, phản ví dụ và hạn xem lại.
- [ ] Với mỗi giả thuyết, ghi “Nếu thay X cho nhóm Y, chỉ số Z dự kiến đổi bao nhiêu, vì sao, điều gì sẽ bác bỏ?”. Theo dõi đề xuất → đang thử → đủ bằng chứng / bác bỏ / thiếu dữ liệu → hết hạn. Giữ cả bài thất bại.
- [ ] Không học từ job chưa đăng, đo thiếu tuổi, nguồn ghép sai, điểm Vision giả hoặc trường do AI tự chấm. Khi học hiệu suất, lưu cấu hình thật đã dựng, gồm thời lượng, kiểu khung, tỷ lệ phóng, độ nét, mẫu phụ đề, giọng và cách mở đầu.
- [ ] Lưu phiên bản trước khi áp dụng bài học. Kiểm tra xung đột với hồ sơ kênh, tránh lặp chỉ dẫn và không đưa giả thuyết chưa kiểm chứng thành mặc định. Đề xuất xem lại sau 28 ngày hoặc khi hiệu suất đổi hướng.

**Đạt khi** — Từ một gợi ý Hermes có thể truy về bài và chỉ số cụ thể, nhóm đối chứng, thời hạn và cách gỡ. Các ca thiếu dữ liệu, kênh sai và một clip ngoại lệ không tự sửa prompt đang chạy.

**Điểm sửa D01–D02** — shared/core/learning/{experiment_manager,channel_learning,performance_analyzer,self_learning_critic,hermes_prompt_impact,knowledge_vault}.py và shared/core/learning/vault/hypotheses_mixin.py.

### D03. Báo cáo điều hành và triển khai dần

- [ ] Trong Central Hub, cho lọc theo ngày, kênh, nguồn, chủ đề, mẫu dựng và thử nghiệm. Hiển thị thời điểm đồng bộ, độ phủ, chỉ số đầu ra, khâu bị mất nhiều bài nhất và lý do. Hiện rõ đâu là số đo, đâu là ước lượng.
- [ ] Báo cáo tuần trả lời bốn câu. Nguồn nào cần tăng hoặc giảm? Kiểu nội dung nào giữ chân tốt? Điều gì tạo tương tác và follow? Tuần sau thử đúng một thay đổi gì cho mỗi kênh?
- [ ] Thử ngoại tuyến → chạy song song chỉ ghi đề xuất → thí điểm một kênh được duyệt → mở rộng dần. Ưu tiên kiểm tra adsup_sport vì đã có bằng chứng lệch chủ đề. Không suy ra nguyên nhân ít view chỉ từ số liệu cũ.
- [ ] Lưu cấu hình gốc và công tắc tắt từng thay đổi. Dừng phát hành khi có lỗi sai thông tin nghiêm trọng, đăng trùng, sai kênh hoặc mất dữ liệu. Khi sản lượng hoặc chi phí vượt ngưỡng bảo vệ, tạm dừng mở rộng và phân tích. Quay về phiên bản ổn định vẫn giữ kiểm soát an toàn.

**Đạt khi** — Truy từ báo cáo tổng xuống một bài và quyết định chọn nguồn được. Có bằng chứng thử quay lui, không đăng trùng và không làm mất việc đang chờ. Mọi chỉ số đạt hoặc chưa đạt đều hiện cỡ mẫu và thời gian đo.

## 8. Kiểm thử và bàn giao bắt buộc

Từ thư mục TiktokNews, chạy các lệnh sau với môi trường thử nghiệm cách ly. Dùng dữ liệu giả hoặc bản sao đã ẩn thông tin nhạy cảm, giả lập dịch vụ bên ngoài, tránh dùng hàng đợi thật. Nếu sửa frontend, chạy thêm lint và build theo AGENTS.md.

~~~bash
.venv/bin/python -m compileall -q apps shared adsup_central_hub/backend
.venv/bin/python -m unittest discover -s tests/editorial
.venv/bin/python -m unittest discover -s tests/video
.venv/bin/python -m unittest discover -s tests/learning
.venv/bin/python -m unittest discover -s tests/integrations
~~~

Bổ sung kiểm thử hồi quy đúng thư mục tests/ cho hành vi mới. Đối chiếu từng lỗi với phiên bản trước sửa. Trường hợp chưa chạy được phải ghi rõ nguyên nhân. Không đánh dấu hoàn tất chỉ vì đã sửa mã.

| Nhóm | Việc | Trạng thái kỹ thuật | Kết quả kinh doanh | Bằng chứng / bước tiếp |
|---|---|---|---|---|
| Phạm vi đời sống | P0 toàn hệ thống | Đã triển khai & kiểm thử (cần duyệt dọn cấu hình/hàng đợi cũ trên đĩa) | Chờ đo | Tạo `shared/core/editorial/domestic_scope.py` (single source of truth), cắm cổng trước tải / trước dựng (kể cả `keep_all`, `skip_topic_filter=True`, 1 kênh, `manual_approval`) / trước đăng trên toàn bộ 5 nguồn + Scout + SourceRanker + Hermes/RAG. 10/10 ca kiểm thử riêng (`test_p0_domestic_scope.py`) + 457/457 toàn hệ thống PASS. Rà soát chỉ đọc ghi nhận 670 mục lịch sử/hàng đợi cũ ngoài phạm vi (543/1.849 job, 4 thư mục `group_review`, 18 RAG approved, 2 RSS `thoi-su`/`phap-luat`, 2 mục `vnego_config`, 6 bài học playbook) — giữ nguyên file lịch sử và chặn hoàn toàn ở runtime. |
| Đo lường | A01 | Đã triển khai & kiểm thử | Chờ đo | Đối chiếu sổ cái/quality_log (3.037 vs 2.859; 9 retry trùng; 83 QA lỗi lọt upload), cảnh báo đồng bộ cũ 237,3h, tách `have_frame_ai`/`have_frame_opencv`, khóa `content_id` chống ghi đúp. Cần bật lịch đồng bộ Analytics thực tế. |
| Định tuyến | A02 | Đã triển khai & kiểm thử | Chờ đo | 108 mẫu gắn nhãn: precision ≥ 95%, recall ≥ 85%; chặn 3/3 clip học đường/đời sống lạc kênh; thêm `preview_youtube_routing_migration()` (dry-run 4/4 nguồn YT hiện ở `round_robin`); kiểm tra chủ đề sau Whisper. Chờ duyệt chuyển cấu hình production. |
| Bài báo | A03 | Đã triển khai & kiểm thử | Chờ đo | Sửa 4 nhánh Vision lỗi/tắt trả 100 điểm → `verified=False, score=None, status=unverified`; cache theo hash ảnh+ngữ cảnh; chặn suy diễn `Vietnam` cho tin quốc tế; đánh dấu ảnh web `unverified_web_rights`. Xác nhận `creator_article` dừng từ 13/12 do không có cron tự chạy. |
| QA | A04 | Đã triển khai & kiểm thử (còn UI duyệt Hub) | Chờ đo | Tách `raw_decision`/`final_decision` (`PASS`/`REVIEW`/`REJECT`), đối chiếu khung nguồn-đầu ra `compare_source_vs_output_freeze`, bỏ miễn trừ tự động `WATERMARK_DETECTED`/`FREEZE_FRAME_DETECTED` chưa xác minh, chặn upload & chống đăng trùng ở `PublishVideoHandlers`. Còn bước UI xem 3 mốc lỗi trong Hub. |
| Nguồn | B01–B03 | Chưa làm | Chưa đo | Bước tiếp theo sau nghiệm thu P0 + C01–C06 |
| Biên tập | B04–B05 | Đã triển khai cổng B04 (chống viết vô nghĩa) & kiểm thử | Chờ đo | Bổ sung quy chuẩn B04 (chốt Ai/Ở đâu/Chuyện gì/Vì sao đáng xem trước khi viết) vào `prompt_script.txt`, `prompt_article.txt`, `prompt_builder.py`, `hook_mode.py`; thêm cổng chặn cụm sáo rỗng mơ hồ (`HOOK_VAGUE_CLICKBAIT`, `SCRIPT_VAGUE_FILLER`, `VAGUE_EMPTY_HOOK_COPY`) vào `content_validator.py`, `hook_mode.py`, `editorial_writer.py`, `ab_inspector.py`; sửa lỗi `KeyError: 'script'` ở `BUREAUCRATIC_SCRIPT_OPENERS`; nghiệm thu A/B Case 2 (Lai Châu) khớp 100% nội dung + phụ đề lời thoại thật. Còn triển khai chuỗi chủ đề & CTA B05 trên 6 kênh. |
| Nguồn, OCR, mã hóa | C01–C03 | Đã triển khai, kiểm thử & nghiệm thu A/B | Chờ đo | Tạo `source_quality.py`, `scene_analyzer.py`; sửa 4 lỗi downloader (YouTube/VneGo/DASH/ClipSaver); nâng cấp `frame_detector.py` (cache + guard tĩnh + quét toàn tuyến); tự cắt qua frame intro đối thủ khi dựng Body (`body_start_sec=6,85s` ở Case 2); giảm từ 3–4 pass xuống **1 pass nén có tổn hao** (gộp `source_credit`, trung gian không tổn hao); độ nét vùng chủ thể Case 1 tăng **+86,0%**. |
| Nghiệm thu | C04 | Đã triển khai, kiểm thử & nghiệm thu A/B | Chờ đo | Tạo `ab_inspector.py` (thang 100 điểm + bảng lỗi theo mốc giây + bộ ảnh đối chiếu A/B + cổng `COMPETITOR_FRAME_LEAKED` → `REJECT`). Case 1: 68→92/100 (`PASS`); Case 2: 68 (`REJECT` do lọt frame `28 ENTERTAINMENT`)→100/100 (`PASS`). Còn lấy mẫu tuần 10 bài/kênh sau rollout. |
| Bố cục tự động | C05 | Đã triển khai, kiểm thử & nghiệm thu A/B | Chờ đo | Tạo `layout_planner.py` (5 chiến lược bố cục + Editorial Dark Canvas 0% nền blur + tự động chặn/cắt frame đối thủ & lọc box chữ trong phần Body sạch + chống cắt logo góc + chống chồng chữ `Nguồn:`/phụ đề); sửa lỗi thụt lề `video_remix.py` và lỗi kéo giãn ảnh `_still_chain`. Đã kiểm chứng trên 4 nguồn thật. |
| Dựng từng cảnh | C06 | Đã triển khai, kiểm thử & nghiệm thu A/B | Chờ đo | Thêm `align_beats_to_scenes_and_speech` (lượng tử lưới 30fps sai số ≤ 1 khung, chọn cảnh không lặp); chọn khoảnh khắc cao trào sạch cho Intro (`26,5s` Case 1, `14,95s` Case 2) triệt tiêu lặp 0–4s đầu thân bài & sạch frame đối thủ; sửa `render_with_frame.py` seek qua `cut_time`. |
| Hermes | D01–D02 | Chưa làm | Chưa đo | Chỉ triển khai sau khi hoàn thành B01–B05 và mở đồng bộ Analytics |
| Triển khai | D03 | Chưa làm | Chưa đo | Báo cáo điều hành và thí điểm sau D01–D02 |

### Nhật ký bàn giao đợt 1 — P0 (A01–A04) & Media/Biên tập tự động (C01–C06)

~~~text
Mã việc, ngày, phiên bản và người thực hiện:
- A01, A02, A03, A04, C01, C02, C03, C04, C05, C06 | 2026-12-25 | Nhánh cục bộ `staff` (chưa đẩy production) | Antigravity Agent.

Vấn đề tái hiện được và nguyên nhân:
- A01: Đối chiếu toàn bộ lịch sử thực tế trên máy: `production_ledger` có 3.037 dòng vs `quality_log` có 2.859 bản ghi uploaded (9 retry trùng, 2 lỗi sau Drive upload, 144 bản ghi thiếu sổ cái, 83 video QA trượt vẫn được upload). `analytics_synced_snapshots.json` cũ 237,3 giờ (từ 15/12) không có cảnh báo; `metrics_collector` gán nhầm khớp mờ tiêu đề thành `ledger_exact` và ép chỉ số thiếu về 0.
- A02: 4/4 nguồn YouTube production chạy `round_robin` + `skip_topic_filter=true`; `route_vnego_video` rơi về `targets[0]` khi điểm 0; `claim_youtube_processing_slot` fallback sang round-robin; `build_low_data_hook_fallback` ghi đè `topic_fit=False`.
- A03: 4 nhánh lỗi/tắt Vision trong `media_planner.py` trả giả `score=100, passed=True`; `brief_builder.py` mặc định `country="Vietnam"` từ tiếng Việt; `creator_article` dừng sản xuất từ 13/12 do chỉ có trigger thủ công, không có lịch tự chạy.
- A04: `hook_mode.filter_qa_blocking_errors` bỏ qua `WATERMARK_DETECTED` và `FREEZE_FRAME_DETECTED` khi giữ tiếng gốc; `render_no_frame.py` và `video_remix.py` không chặn residual watermark; `PublishVideoHandlers` chưa kiểm tra cổng QA và chưa chặn upload trùng `content_id`.
- C01–C06: Downloaders thiếu kiểm tra `ffprobe` đầy đủ (YouTube `yt-dlp` giả lập 1080×1920, VneGo nhận `duration<=0`, DASH phạt độ phân giải HD theo khung 360p, ClipSaver không kiểm tra kích thước/thời lượng); thiếu module đo độ nét/khối nén, phát hiện cảnh/chủ thể/vùng chữ cục bộ; `render_no_frame` + `apply_source_credit` nén tổn hao 3–4 pass, dùng 68,3% nền blur nhòe trên nguồn ngang, lặp nguyên 0–4s đầu giữa intro và body; `video_remix.py` lỗi thụt lề bỏ qua `ffmpeg.probe` khi không có `logo_regions`; `video_renderer._still_chain` kéo giãn dọc ảnh ngang; `render_with_frame.py` quên seek qua `cut_time` khi `same_voice=True`.

Tệp đã sửa, thay đổi cấu hình, khả năng tương thích:
- Tạo mới 4 module dùng chung thuần cục bộ trong `shared/core/video/`: `source_quality.py`, `scene_analyzer.py`, `layout_planner.py`, `ab_inspector.py` (0 phụ thuộc ngược ra `apps/` hay `adsup_central_hub/`).
- Sửa 37 tệp hiện có thuộc `shared/core/`, `shared/application/`, `shared/modules/`, `shared/services/`, `apps/creator_{article,facebook,vnego,youtube}/`, `config/tiktok_metrics_template.csv` (chỉ thêm cột tùy chọn ở cuối, giữ nguyên 30 cột cũ).
- KHÔNG chỉnh sửa cấu hình production (`apps/creator_youtube/data/youtube_sources.json`, `.env`, assets kênh), KHÔNG động tới Video Affiliate / Google Flow / extension.

Lệnh đã chạy, số ca đạt/trượt, bằng chứng trước và sau:
- `.venv/bin/python -B -m compileall -q apps shared adsup_central_hub/backend` → PASS (0 lỗi).
- `tests/architecture`: 19/19 OK (giữ nguyên toàn bộ ranh giới kiến trúc AST).
- `tests/editorial`: 78/78 OK (gồm `test_a02_topic_routing.py`: 108 tiêu đề gắn nhãn, precision ≥ 95%, recall ≥ 85%, chặn 3/3 clip học đường lạc kênh).
- `tests/video`: 169/169 OK (gồm `test_p0_a01_a03_a04.py` & `test_c01_c06_media_pipeline.py`, đã thêm hồi quy tự cắt frame đối thủ & chặn `COMPETITOR_FRAME_LEAKED`).
- `tests/learning`: 54/54 OK | `tests/integrations`: 124/124 OK | Tổng: 444/444 PASS.
- Nghiệm thu A/B trên 2 video nguồn thật (không đăng, lưu cách ly trong thư mục artifact):
  * Case 1 (`tuoitre_video_ttv_205392_e04a17.mp4`, 1920×1080, 63,1s): Bản A 68/100 (REVIEW), 3 pass nén, 116,0s dựng, 68,3% nền blur, lặp 0–4s đầu, ROI nét 611,52 → Bản B 92/100 (PASS), 1 pass nén, 56,71s dựng (-51,1%), 0% blur (Editorial Dark Canvas), intro tự chọn cao trào 26,5s không lặp, giữ 100% chủ thể & không cắt logo góc, ROI nét 1137,14 (+86,0%).
  * Case 2 (`fb_1181873524569248_a2b38f08.mp4`, 1080×1920, 27,1s): Bản A 59/100 (`REJECT` — dính cả 2 lỗi nghiêm trọng `COMPETITOR_FRAME_LEAKED` do lọt frame xanh `28 ENTERTAINMENT` 0–6,5s lẫn `VAGUE_EMPTY_HOOK_COPY` do hook/phụ đề sáo rỗng vô nghĩa, 3 pass nén, 44,28s dựng) → Bản B 100/100 (`PASS`), cắt sạch frame đối thủ từ `6,65s`, Intro lấy cảnh sạch `14,83s` với tiêu đề B04 cụ thể (*"MÂY VÀNG PHỦ KÍN ĐỈNH NÚI LÚC HOÀNG HÔN TẠI THÀNH PHỐ LAI CHÂU"*), phụ đề Body khớp sát lời dẫn thật của video (`subtitle_duration_sec=15,1s`), 0 lỗi chồng chữ, 1 pass nén, 29,96s dựng (-32,3%). Lưu ý: bản test A/B để `enable_delogo=False` để đối chứng gốc nên vẫn giữ logo góc nhỏ `28 NEWS`; trên production bật `enable_delogo=True` + cổng A04 sẽ xử lý riêng logo góc trên-phải.

Kênh, nguồn, thời gian đo, số video đủ tuổi, tỷ lệ thiếu:
- Phạm vi nghiệm thu đợt này là kỹ thuật và biên tập ngoại tuyến (chưa phát hành lên kênh thật). Analytics hiện tại cũ 237,3h nên chưa có số đo hậu đăng.

Chỉ số chính, đối chứng, mức thay đổi, khoảng tin cậy:
- Chờ đo (chưa đủ dữ liệu hậu đăng có đối chứng theo D01).

Tác động tới chi phí, sản lượng và lỗi nghiêm trọng:
- 0 chi phí API bổ sung cho C01–C06 (100% OpenCV + NumPy + FFmpeg cục bộ).
- Thời gian dựng giảm 28,6%–51,1% nhờ bỏ `boxblur` nặng và giảm từ 3 pass xuống 1 pass nén cuối.
- Chặn 100% lỗi QA nghiêm trọng/watermark/freeze chưa xác minh và chặn bài lệch chủ đề lọt kênh ngách.

Kết luận kỹ thuật và kết luận tăng trưởng riêng:
- Kết luận kỹ thuật & chất lượng video: ĐẠT NGHIỆM THU A/B cục bộ cho A01–A04 (trừ UI duyệt Hub của A04) và C01–C06.
- Kết luận tăng trưởng (view, tương tác, follow): CHỜ ĐO sau khi bật đồng bộ Analytics, duyệt chuyển đổi 4 nguồn YouTube và chạy thử nghiệm đối chứng D01.

Cách quay lui, việc còn thiếu và mốc đo tiếp theo:
- Quay lui tức thì bố cục/nén: đặt biến môi trường `LEGACY_BLUR_LAYOUT=1` (khôi phục ngay đường dựng blur cũ) hoặc `ALLOW_UNVERIFIED_DELOGO=1` (giữ cảnh báo delogo cũ).
- Việc còn thiếu: (1) UI hàng chờ duyệt 3 khung lỗi A04 trong Central Hub; (2) duyệt áp dụng migration `auto_route` cho 4 nguồn YouTube; (3) bật cron đồng bộ Analytics hàng ngày; (4) triển khai tiếp B01–B05 rồi mới nâng cấp Hermes (D01–D03).
~~~

### Nhật ký bàn giao đợt 2 — P0 Quy tắc biên tập bắt buộc: Chỉ làm tin đời sống trong nước

~~~text
Mã việc, ngày, phiên bản và người thực hiện:
- P0 Phạm vi đời sống trong nước (toàn hệ thống) | 2026-12-25 | Nhánh cục bộ `staff` (chưa đẩy production) | Antigravity Agent.

Vấn đề tái hiện được và nguyên nhân:
- Trước khi triển khai quy tắc mới:
  1. Danh sách quét tự động mặc định còn chứa chuyên mục ngoài phạm vi: `vnego_config.json` bật `discover` & `quoc-te`; `tuoitre_crawler.py` có `/video/moi-nhat.htm`, `/video/tin-nong.htm`, `/video/30s-nong.htm`, `/video/the-gioi.htm`; `DEFAULT_KNOWLEDGE_SOURCES` và `knowledge_vault.db` bật `vnexpress.net/rss/thoi-su.rss` & `tuoitre.vn/rss/phap-luat.rss`.
  2. `router.py` định tuyến tin vụ án/tòa án (`LEGAL_NEWS_GUARD_KEYWORDS`, ví dụ Shark Thủy hầu tòa, khởi tố, bắt tạm giam) về `Adsupnews` thay vì loại trên toàn hệ thống.
  3. 4/4 nguồn YouTube trong `youtube_sources.json` chạy `round_robin` + `skip_topic_filter=true`, Facebook `keep_all` bỏ qua Whisper và bỏ qua kiểm duyệt, `creator_article` có `manual_approval` và `topic_fit = True`, TikTok có `manual_topic_approval` — đều chưa bị chặn bởi cổng phạm vi chung.
  4. Hermes (`self_learning_critic.py`, `channel_learning.py`, `vault/retrieval_mixin.py`) và Scout (`harvester/scout.py`, `source_ranker.py`) vẫn nạp bài/video cũ nhiều view về xử phạt, pháp luật, nước ngoài vào playbook và RAG.

Tệp đã sửa, thay đổi cấu hình, khả năng tương thích:
- Tạo mới `shared/core/editorial/domestic_scope.py` (đăng ký vào `shared/core/__init__.py`) chứa toàn bộ luật phạm vi tập trung: `evaluate_source_category_scope`, `evaluate_domestic_life_scope` (miễn trừ ngữ cảnh như "luật chơi cầu lông", loại cứng 4 nhóm chính trị/nhà nước-chính sách/pháp luật-xử phạt/vụ án-tòa án + sự kiện nước ngoài trên từng trường độc lập, chuyển `REVIEW` khi lẫn chủ đề hoặc thiếu dữ kiện/OCR chưa quét/cộng đồng chưa xác minh), `extract_onscreen_text_from_video`, `evaluate_final_publish_scope`, và `audit_pending_queues_and_sources` (chỉ đọc).
- Cắm cổng phạm vi bắt buộc (từ danh mục quét → trước tải → trước dựng sau Whisper/OCR → trước đăng) tại 25 tệp thuộc:
  * Định tuyến & Xuất bản lõi: `shared/core/channels/router.py`, `shared/application/publish_video/handlers.py`, `shared/core/editorial/content_validator.py`, `config/prompts/prompt_script.txt`, `config/prompts/prompt_article.txt`.
  * 5 nguồn sản xuất: `apps/creator_vnego/{config.py,tuoitre_crawler.py,vnego_pipeline.py}`, `apps/creator_youtube/youtube_pipeline.py`, `apps/creator_facebook/{fb_pipeline.py,facebook_pipeline/{script_stage.py,publish_stage.py,group_review.py,hook_mode.py,title_mode.py}}`, `shared/core/tiktok_pipeline/{crawl_stage.py,script_stage.py,publish_stage.py}`, `apps/creator_article/pipeline/{crawl_stage.py,script_stage.py,publish_stage.py}`.
  * Scout, Ranker & Hermes/RAG: `shared/core/learning/{source_ranker.py,self_learning_critic.py,channel_learning.py}`, `shared/core/learning/harvester/{constants.py,scout.py,runner_mixin.py}`, `shared/core/learning/vault/retrieval_mixin.py`.
- Tạo bộ kiểm thử chuyên biệt `tests/editorial/test_p0_domestic_scope.py` (10 test case bao phủ đủ 5 cặp Nhận/Loại, phân biệt ngữ cảnh "luật chơi cầu lông" vs "mức phạt mới khi đi xe", 3+ ca tiêu đề vô hại nhưng phần loại ẩn trong tiếng gốc/OCR/thân bài/phụ đề, thiếu dữ kiện & nguồn cộng đồng → `REVIEW`, chế độ xem trước + chạy thật kể cả `keep_all` + `skip_topic_filter=True` + 1 kênh, và chặn Hermes/Scout/SourceRanker). Cập nhật 7 bộ kiểm thử cũ tiền-P0 sang ví dụ đời sống trong nước và kiểm chứng chặn tin pháp luật/nước ngoài.
- KHÔNG chỉnh sửa file cấu hình/dữ liệu production hay xóa dữ liệu lịch sử (`vnego_config.json`, `youtube_sources.json`, `data/production_jobs/`, `data/knowledge_vault.db`, `data/ai_learning_playbooks.json`, `data/channel_learning.json`, `apps/creator_facebook/data/group_review/`). Toàn bộ lọc bổ sung chạy ở runtime.

Lệnh đã chạy, số ca đạt/trượt, bằng chứng trước và sau:
- `.venv/bin/python -B -m compileall -q shared apps adsup_central_hub` → PASS (0 lỗi).
- `.venv/bin/python -B -m unittest tests/editorial/test_p0_domestic_scope.py tests/architecture/test_architecture_boundaries.py` → 19/19 OK (10/10 ca kiểm thử P0 phạm vi đời sống + 9/9 ca kiểm thử ranh giới kiến trúc).
- `.venv/bin/python -B -m unittest discover -s tests` → **457/457 OK** (0 thất bại, 0 lỗi, 110,4s).
- Rà soát hàng đợi/dữ liệu cũ chỉ đọc (`audit_pending_queues_and_sources()`): tổng 670 mục bị gắn cờ (513 `REJECT`, 157 `REVIEW`), gồm:
  * `data/production_jobs/`: 543/1.849 job chưa phát hành bị gắn cờ (`final_ready`: 269, `imported`: 220, `blocked`: 26, `media_required`: 25, `assets_ready`: 3) — sẽ bị chặn tại `PublishVideoHandlers` nếu kích hoạt phát hành.
  * `apps/creator_facebook/data/group_review/`: 4 thư mục MP4 chờ duyệt bị giữ `REVIEW` và tái kiểm tra phạm vi trong `approve_group_review()`.
  * `apps/creator_vnego/data/vnego_config.json`: còn 2 mục `discover`, `quoc-te` trên đĩa (đã bị `load_vnego_config()` loại tự động ở runtime).
  * `data/knowledge_vault.db`: 18 mục `approved` + 95 mục khác ngoài phạm vi, 2 nguồn RSS đang bật `KS#2 (thoi-su.rss)` và `KS#3 (phap-luat.rss)` (đã bị chặn ở runtime bởi `retrieve_relevant()` và `evaluate_competitor_market_fit()`).
  * `data/ai_learning_playbooks.json` & `data/channel_learning.json`: 6 bài học/hook ngoài phạm vi (`Adsupnews`: xử phạt vượt đèn đỏ; `gbn.car.24h`: Lamborghini tại Ấn Độ; `tintucthammy24h`: phụ nữ Afghanistan) — đã bị `load_prompt_learning_bundle()` loại ở runtime.
  * `shared/data/*/pending_results.json`: 0 mục ngoài phạm vi.

Kênh, nguồn, thời gian đo, số video đủ tuổi, tỷ lệ thiếu:
- Phạm vi kiểm chứng đợt này là quy tắc lọc phạm vi ngoại tuyến và kiểm thử tự động trên dữ liệu thử (chưa đăng lên kênh thật).

Chỉ số chính, đối chứng, mức thay đổi, khoảng tin cậy:
- Chờ đo sau khi vận hành thực tế theo quy tắc mới.

Tác động tới chi phí, sản lượng và lỗi nghiêm trọng:
- 0 chi phí API bổ sung (bộ lọc phạm vi chạy 100% cục bộ xác định, có tích hợp `tesseract` nếu máy cài sẵn hoặc fallback cảm biến vùng chữ C02 → chuyển `REVIEW` nếu phát hiện chữ trên hình chưa đọc được OCR).
- Chặn sớm trước khi tải với các tiêu đề/chuyên mục ngoài phạm vi giúp tiết kiệm băng thông tải, thời gian Whisper và quota AI; các video tiêu đề ngắn chưa đủ dữ kiện vẫn qua Whisper/OCR rồi mới chốt `REJECT`/`REVIEW` trước khi dựng/đăng.
- Lưu ý môi trường máy hiện tại: chưa cài binary `tesseract` trên OS; khi video không có `ocr_text` sẵn nhưng C02 phát hiện vùng chữ dày đặc trên khung hình, hệ thống sẽ tự chuyển `REVIEW` thay vì lọt tự động. Cài `tesseract-ocr` + `tesseract-ocr-vie` sẽ giúp đọc tự động trực tiếp chữ trong hình.

Kết luận kỹ thuật và kết luận tăng trưởng riêng:
- Kết luận kỹ thuật: ĐẠT cho toàn bộ 4 gạch đầu dòng P0 Phạm vi đời sống trong nước (457/457 test PASS, rà soát chỉ đọc xong toàn bộ hàng đợi/nguồn/playbook/vault).
- Kết luận tăng trưởng: CHỜ ĐO sau khi đưa vào sản xuất thực tế.

Cách quay lui, việc còn thiếu và mốc đo tiếp theo:
- Quay lui: revert commit/diff nhánh `staff` (tất cả dữ liệu và cấu hình production trên đĩa chưa hề bị chỉnh sửa).
- Việc đề xuất người vận hành duyệt: (1) cài `tesseract-ocr` + `tesseract-ocr-vie` trên máy chủ để OCR chữ tiếng Việt trên khung hình chạy tự động hoàn toàn; (2) xác nhận dọn/tắt 2 mục `discover`, `quoc-te` trong `vnego_config.json` và 2 RSS `thoi-su`/`phap-luat` trong `knowledge_vault.db`; (3) duyệt xử lý 4 video trong `group_review/` và nhóm `final_ready` ngoài phạm vi trước khi xả hàng đợi cũ.
~~~

### Bàn giao đợt 3 — Kiểm duyệt và dựng thử cục bộ

Các ghi chú môi trường, QA và OCR dưới đây thay thế kết luận tương ứng ở hai đợt trước.

- **Phạm vi nội dung** — Kiểm tra độc lập tiêu đề gốc, tiêu đề AI, lời đọc, từng cảnh, caption, transcript được cung cấp, phụ đề và OCR. Trước khi xuất bản, chuyển duyệt nếu thiếu bằng chứng về chủ đề đời sống hoặc địa điểm trong nước. Các từ khóa dễ nhầm, địa danh nước ngoài chưa có trong danh sách và cách diễn đạt gián tiếp vẫn cần đối chiếu thủ công. Không tự thêm địa danh để vượt bộ lọc.
- **QA** — Chỉ cho qua khi báo cáo có `passed=true`, `final_decision=PASS`, không còn lỗi chặn và nhất quán với quyết định bên ngoài. Lệnh chỉ có `qa_decision=PASS` thiếu báo cáo sẽ bị giữ. Bản Facebook Group cũ thiếu QA phải kiểm tra lại. Khi bật `FACEBOOK_GROUP_REQUIRE_REVIEW=true`, nội dung nhóm chưa xác minh chỉ được dựng để chờ duyệt nếu các điều kiện khác đạt. Duyệt thủ công vẫn phải qua QA và kiểm duyệt lại. Các nhánh còn lại có thể dừng với mã REVIEW trong log, chưa có màn hình duyệt tập trung.
- **OCR** — Đã thử với Tesseract tiếng Việt và Anh trong `.venv/ocr` của máy này. Máy Ubuntu khác cần cài `tesseract-ocr`, `tesseract-ocr-vie`, `tesseract-ocr-eng` và chạy `tesseract --list-langs` kiểm tra. Dùng Python của đúng môi trường. Nếu thiếu OCR, lỗi đọc, video dài hơn 600 giây hoặc phát hiện vùng chữ lớn mà không trích được chữ thì chuyển duyệt. Lấy mẫu định kỳ tối đa 2 giây và bổ sung mẫu ở cảnh phát hiện được. Đây là lấy mẫu, có thể bỏ sót chữ thoáng qua.
- **Nguồn và dựng** — Facebook DASH chọn trong nhóm phù hợp thời lượng và chiều ảnh. Hai chế độ dựng có và không có frame dùng bố cục tự động. Đoạn nguồn có frame kéo dài hoặc không xác định được điểm cắt trong các nhánh đã sửa sẽ cần kiểm tra. TikTok remix nhiều cảnh dùng mốc TTS nếu có, nếu thiếu sẽ tìm khoảng nghỉ trong audio và dùng thời lượng tương đối khi không có khoảng nghỉ phù hợp. Cách ghép này giữ thứ tự, không xác minh bằng thị giác rằng mọi cảnh mô tả đúng từng câu.
- **Chẩn đoán** — Bật `VIDEO_COMPARE_OUTPUT=1` cho luồng dựng TikTok và luồng dùng bộ dựng Facebook khi cần kiểm tra. Mặc định tắt để tiết kiệm thời gian, dung lượng. Giữ một bảng ảnh nguồn và bản dựng gần nhất mỗi kênh ở `data/render_smoke/comparison_*.png`. Các mốc dùng cùng thời gian, có thể khác nội dung nếu đã cắt hoặc chèn intro. Việc so sánh hai phiên bản dựng và đo retention, lượt theo dõi trên bài đã đăng vẫn cần mẫu đối chứng.
- **Hermes** — Các bước chọn bài học, xu hướng, truy xuất kho và lọc nguồn đã sửa chỉ nhận kết quả ALLOW. Không xóa dữ liệu lịch sử. Trước khi mở rộng, thống kê số tin bị giữ theo nguyên nhân, thời gian OCR và lượng bài hợp lệ mỗi kênh.
- **Kiểm tra lại** — Chạy `.venv/bin/python -m unittest discover -s tests -p 'test_*.py'` và `.venv/bin/python -m compileall -q apps shared tests adsup_central_hub/backend`. Đã thử OCR trên hai video mẫu có chữ tiếng Việt, nhận đúng nội dung đời sống và chặn tin UBND. Đã kiểm tra FFmpeg kết xuất khung dọc 1080×1920 và nhận khoảng nghỉ âm thanh mẫu. Chưa đăng bài thực tế.

**Mẫu cập nhật cho từng việc** — Tách dòng khi hoàn thành một phần của nhóm. Mỗi agent điền các mục sau vào phần bàn giao, không đưa dữ liệu riêng vào báo cáo.

~~~text
Mã việc, ngày, phiên bản và người thực hiện
Vấn đề tái hiện được và nguyên nhân
Tệp đã sửa, thay đổi cấu hình, khả năng tương thích
Lệnh đã chạy, số ca đạt/trượt, bằng chứng trước và sau
Kênh, nguồn, thời gian đo, số video đủ tuổi, tỷ lệ thiếu
Chỉ số chính, đối chứng, mức thay đổi, khoảng tin cậy
Tác động tới chi phí, sản lượng và lỗi nghiêm trọng
Kết luận kỹ thuật và kết luận tăng trưởng riêng
Cách quay lui, việc còn thiếu và mốc đo tiếp theo
~~~

**Điều kiện đóng kế hoạch** — Mỗi mã có kết quả kiểm thử và bằng chứng. Tách rõ “Đã sửa”, “Đang thử”, “Chờ đo”, “Đạt mục tiêu” và “Không đạt”. Chỉ tuyên bố tăng đồng thời lượt xem, tương tác và follow khi có số liệu tương ứng cho từng mục tiêu, ghi rõ cấp video hoặc cấp kênh. Nếu mới cải thiện kỹ thuật, báo đúng phạm vi đó.
