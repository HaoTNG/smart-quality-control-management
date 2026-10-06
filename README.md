# T4 SQC Kiosk (`t4_sqc_kios`)

Module Odoo 19 `t4_sqc_kios`, version `19.0.1.6.0`. Module chỉ quản lý thiết bị kiosk và màn hình KCS; dữ liệu KCS (Kế hoạch, Tài liệu, Lỗi, Lượt kiểm tra, Kết quả) và Nhân viên KCS thuộc module `t4_sqc`. Màn hình kiosk là trang hard-code (JavaScript thuần, không OWL, không Screen Builder).

## Luồng chính

1. Kiosk có UUID tự sinh. Máy đăng ký bằng mã tại `/sqc-kiosk/connect`, nhận cookie terminal; mở `/sqc-kiosk` sẽ chuyển tới màn hình `/kcs-kiosk/<UUID>` của chính máy đó.
2. Thiết bị (nhận diện qua cookie terminal, UUID trên URL phải khớp) có Nhà xưởng, Chuyền, Vị trí; Kế hoạch KCS được tìm theo thời gian trên Chuyền đó.
3. Kế hoạch KCS cung cấp thời gian, Sản phẩm, Variant và Tài liệu KCS.
4. Kiosk hiển thị toàn bộ lỗi đang sử dụng trong hệ thống làm checklist (mỗi lỗi một dòng, nhóm theo Category): `t4_sqc` tạo công đoạn kỹ thuật nội bộ "KCS-TONG" cho mỗi lượt KCS, không còn cấu hình Công đoạn.
5. Chỉ thiết bị ở trạng thái **Đang sử dụng** mới được vào kiosk và đăng nhập bằng Mã nhân viên (10 số) + PIN (6 số). Các trạng thái khác hiện thông báo thiết bị không khả dụng; màn hình tự kiểm tra lại để mở kiosk khi thiết bị được bàn giao. Máy đã thanh lý bị thu hồi cookie terminal và UUID cũ; trình duyệt cần đăng ký/kết nối một terminal hợp lệ khác.
6. Màn hình KCS ban đầu bị khóa cho tới khi quét RFID.
7. Quét RFID lần 1 -> Product lấy theo Kế hoạch KCS của kiosk (không suy ngược từ tag); tag là serial của Product Item `stock.lot` - chưa có thì tự tạo, đã gán cho sản phẩm khác thì báo lỗi. Chọn Tài liệu KCS ưu tiên theo đúng variant, tạo/mở `t4.sqc.inspection` và mở khóa.
8. Nếu RFID đã từng KCS trong cùng Kế hoạch, các lỗi của Result gần nhất được nạp sẵn thành FAIL (kèm vị trí) và hiện banner **KẾT QUẢ KCS TRƯỚC**. Bỏ tick = xác nhận lỗi đã sửa.
9. Chạm vào dòng lỗi để chọn lỗi đó (không xóa vị trí đã có); chạm lại đúng dòng đang chọn để tắt lỗi (xóa các vị trí của lỗi đó). Bấm lên ảnh **mặt trước / mặt sau** để đánh dấu vị trí (mỗi điểm lưu `x`, `y` theo phần trăm và `side`). Bấm lên áo trước khi chọn lỗi thì hiện modal chọn lỗi cho vị trí đó. Bấm vào dấu X để xóa điểm đó. Màn hình cảm ứng được chống "double touch".
10. Quét đúng RFID lần 2 -> nếu thời gian KCS ngắn hơn `kcs_min_seconds` (cấu hình `t4.sqc.config`, 0 = tắt) thì hiện modal xác nhận; sau đó `action_finish_kiosk` chốt lượt (ô chưa tick = PASS) và tạo `t4.sqc.result`, kiosk quay về màn hình chờ sản phẩm tiếp theo. RFID lần 2 khác thẻ lần 1 thì báo lỗi.
11. Nút lịch sử (biểu tượng đồng hồ trên header, khi đang KCS) mở **LỊCH SỬ LỖI** ngay trong khung bên trái: mỗi lần KCS một thẻ "KCS Lần N", lỗi cùng tên được gộp và cộng số lượng; phiếu FAILED / Không thể sửa tô đỏ.

Header: mã SKU sản phẩm, nút lịch sử và avatar nhân viên (ảnh hr.employee; bấm để mở menu Đăng xuất). Khi đang KCS, thanh trên hiện bộ đếm thời gian tính theo đồng hồ server, đổi màu khi đủ `kcs_min_seconds`.

Kiosk không còn màn hình Repair/Re-KCS và nút `HOÀN TẤT CÔNG ĐOẠN`; route `/finish` và `/repair/complete` vẫn giữ cho client cũ. Phiếu có kết quả gần nhất FAILED chưa sửa hoặc Không thể sửa thì không lưu được phiếu KCS mới (lỗi hiện ở lần quét thứ 2), cần sửa chữa ở backend `t4_sqc` trước.

## Quét RFID

- Bấm **QUÉT RFID**: trình duyệt gọi `/api/kcs-kiosk/rfid/scan/<uuid>`, Odoo (server-side, `services/rfid_gateway.py`) hỏi FastAPI UHF RFID Gateway lấy một EPC rồi đưa vào `/api/kcs-kiosk/rfid/<uuid>`. Trình duyệt không nói chuyện trực tiếp với gateway.
- URL gateway: field **URL RFID Gateway** trên form thiết bị, mặc định System Parameter `t4_sqc_kios.rfid_gateway_url`, không có thì `http://127.0.0.1:8090`. Odoo chạy trong Docker thì dùng `http://host.docker.internal:8090|8091` (`127.0.0.1` là chính container Odoo).
  - `t4_sqc_terminal/app` (phần cứng thật, cổng 8090): gọi `POST /scan`.
  - `t4_sqc_terminal/virtual_device` (Mock Simulator, cổng 8091): không có `/scan` (404) nên tự chuyển sang `mode/answer` + `GET /read/epc`.
- **Gateway lỗi / không có phần cứng**: hiện modal nhập mã RFID thủ công.

## Cấu hình

### Kiosk

Menu **Kiosk** (`views/sqc_kiosk_menus.xml`):

- **Thiết bị**:
  - **Tất cả thiết bị**: danh sách phẳng, thấy máy ngay không phải bấm mở nhóm. Sắp xếp sẵn: máy **chờ setup** (Tồn kho) lên đầu, tô vàng đậm; rồi theo Danh mục › Xưởng › Chuyền › tình trạng tài sản; máy **Vô hiệu hóa** xuống cuối, chữ mờ. Nút đổi sang **Kanban**: mỗi cột một Chuyền (cột không có Chuyền = máy chờ setup), thẻ máy có trạng thái, kết nối, người đang dùng; không kéo thả. Thanh lọc trái (cả 2 kiểu xem): Danh mục, Xưởng, Chuyền. Vẫn gộp nhóm được trong ô tìm kiếm khi cần.
  - **Trạng thái thiết bị**: thanh lọc trái là tình trạng tài sản và trạng thái terminal bị vô hiệu hóa. Bên phải là máy gộp sẵn theo **Xưởng › Chuyền** (các nhóm mở sẵn), kèm trạng thái cấu hình và kết nối.
  - Lọc Trạng thái, Kết nối trong ô tìm kiếm.
  - Không có menu riêng cho từng danh mục (KCS, Sửa chữa, …): chọn danh mục ở thanh lọc trái của Tất cả thiết bị.
- **Thiết bị › Danh mục**: danh sách các danh mục; **New** để thêm danh mục (tên, mã = tiền tố mã đăng ký, **Loại màn hình** KCS / Sửa chữa, số máy tối đa).
- **Đăng ký thiết bị**: chỉ còn **Lịch sử đăng ký** (mã đã dùng + thiết bị được tạo). Mã mới được cấp từ menu **SQC › Kiosk › Tạo mã đăng ký terminal**; mỗi mã dùng một lần và hết hạn sau 10 phút.
- **Giám sát**: Đang online / Mất kết nối / Cảnh báo.
- **Lịch sử**: Lịch sử thiết bị (nhật ký sự kiện) / Lịch sử phiên đăng nhập.

Ngoài app Kiosk, menu **SQC › Kiosk** (của `t4_sqc`) có **Kiosk Launcher** (sao chép địa chỉ `/sqc-kiosk/connect`, mở danh sách thiết bị) và **Tạo mã đăng ký terminal**.

Không có menu riêng cho từng tình trạng tài sản (Tồn kho, Đang sử dụng, Bảo trì, Hỏng...): chọn ở thanh trái của Trạng thái thiết bị (hoặc bộ lọc trong Tất cả thiết bị).

Form thiết bị: Tên thiết bị, UUID (tự sinh, readonly; xuất hiện trong URL kiosk nhưng không phải mật khẩu), Danh mục (KCS/Sửa chữa, cố định sau khi đăng ký), Nhà xưởng, Chuyền, Vị trí, URL RFID Gateway. URL kết nối dùng chung cho mọi máy là `/sqc-kiosk/connect`.

**Lịch sử thiết bị** (`t4.sqc.kiosk.device.log`, chỉ ghi thêm): tự ghi khi đăng ký (kèm mã đăng ký đã dùng), xác nhận cấu hình, đưa về chờ cấu hình, bàn giao/đưa vào sử dụng, trả về tồn kho, chuyển bảo trì, đánh dấu hỏng, ngừng hoạt động/thanh lý và thu hồi quyền terminal, vô hiệu hóa/kích hoạt, lưu trữ/khôi phục, đổi Xưởng/Chuyền (ghi cũ → mới), buộc đăng xuất. Mỗi dòng có thời gian, người thao tác, tên và loại máy lúc ghi; xóa thiết bị vẫn giữ được lịch sử. Form thiết bị có nút **Lịch sử**.

Thao tác **Thanh lý / Ngừng hoạt động** nằm trong menu **Hành động** của form thiết bị (không nằm ở header); cần xác nhận trong hộp thoại nêu rõ việc đóng phiên và thu hồi credential terminal.

#### Trạng thái tài sản, cấu hình và kết nối

Tình trạng tài sản được lấy từ `status`; không suy ra từ việc nhân viên có đang đăng nhập hay không. `operational_status` chỉ thêm trạng thái **Vô hiệu hóa** khi terminal bị khóa để hỗ trợ lọc:

| Tình trạng tài sản / trạng thái terminal | Trạng thái thiết bị hiển thị |
|---|---|
| Terminal bị vô hiệu hóa | Vô hiệu hóa |
| Tồn kho / Đang sử dụng / Bảo trì / Hỏng / Ngừng hoạt động | Giữ nguyên tình trạng tài sản |

Trạng thái cấu hình độc lập: **Chờ cấu hình / Đã cấu hình / Đã vô hiệu hóa**. Login/logout/timeout không tự thay đổi tình trạng tài sản.

Workflow: thiết bị mới vào **Tồn kho / Chờ cấu hình**; **Xác nhận đã cấu hình** (cần Xưởng + Chuyền) chỉ cập nhật cấu hình, vẫn ở kho. **Bàn giao / Đưa vào sử dụng** chuyển tình trạng tài sản sang **Đang sử dụng**. **Trả về Tồn kho** giữ nguyên Xưởng/Chuyền trên hồ sơ và đóng phiên kiosk đang mở. Bảo trì / Hỏng / Ngừng hoạt động cũng đóng phiên. Vô hiệu hóa khóa terminal, không xóa cookie; kích hoạt khôi phục trạng thái cấu hình trước đó. Kiosk chỉ cho đăng nhập khi thiết bị đã cấu hình, được bàn giao và không bị vô hiệu hóa / Bảo trì / Hỏng / Ngừng hoạt động.

**Trạng thái kết nối** (`connection_status`) suy ra từ hoạt động gần nhất của phiên nhân viên đã đăng nhập (`last_seen`): ≤ `t4_sqc_kios.connection_online_minutes` (mặc định 6) phút → Online; ≤ `t4_sqc_kios.connection_offline_minutes` (mặc định 15) phút → Cảnh báo; lâu hơn → Offline; chưa có hoạt động nhân viên hợp lệ → Chưa xác định. Kiosk gọi `POST /api/kcs-kiosk/heartbeat/<uuid>` mỗi 5 phút; backend chỉ cập nhật `last_seen` khi cookie terminal khớp UUID và phiên nhân viên còn hiệu lực. Các request kiosk có xác thực nhân viên cũng cập nhật hoạt động (ghi DB tối đa 1 lần/phút). Mở trang, kết nối terminal, context chưa đăng nhập và heartbeat không có nhân viên không làm thiết bị Online. Offline **không bao giờ** làm đổi tình trạng tài sản (mất mạng ≠ hỏng máy).

Bộ lọc trong Tất cả thiết bị: từng tình trạng tài sản, trạng thái terminal, từng Trạng thái kết nối (lọc trong cùng nhóm là HOẶC, khác nhóm là VÀ), Danh mục / Nhà xưởng / Chuyền (ô tìm kiếm hoặc group by), Đã lưu trữ. Ô tìm kiếm tìm theo tên, vị trí, UUID.

#### Danh mục thiết bị + giới hạn số máy

Mặc định có KCS và Sửa chữa; thêm danh mục khác ở **Thiết bị › Danh mục** (field `active` ẩn, không lưu trữ danh mục). **Loại màn hình** của danh mục quyết định màn hình kiosk và nhân viên được đăng nhập (KCS ↔ Nhân viên KCS, Sửa chữa ↔ Nhân viên Sửa chữa). Mỗi danh mục có **Số lượng máy tối đa** (admin sửa), **Số máy đang có** và **Số máy còn lại** (tính từ thiết bị thật, không lưu). Mặc định KCS 20, Sửa chữa 10.

- Mọi thiết bị **chưa lưu trữ** đều chiếm một suất, kể cả Bảo trì, Hỏng, Ngừng hoạt động, Vô hiệu hóa. Lưu trữ (archive) hoặc xóa thiết bị để trả suất; bỏ lưu trữ cần còn suất.
- Mã đăng ký **không** chiếm suất (chưa dùng, hết hạn, thu hồi đều không ảnh hưởng).
- Không cho đặt Số lượng tối đa nhỏ hơn số máy đang có.
- Backend kiểm tra suất ngay khi tạo thiết bị (enrollment hoặc tạo tay). Hết suất thì enrollment bị từ chối (HTTP 409, `code: "capacity_full"`), mã đăng ký **không bị tiêu** và dùng lại được khi có suất trong thời hạn còn lại. Hai máy đăng ký đồng thời cùng danh mục không thể cùng vượt giới hạn (khóa dòng danh mục, Odoo tự chạy lại request bị xung đột).
- Mã kỹ thuật danh mục `KCS` / `SC` giữ nguyên (ánh xạ sang loại terminal kcs / repair).

### Máy lấy Kế hoạch KCS theo thời gian

Kế hoạch KCS không gán thiết bị. Máy tìm kế hoạch (`_find_plan`): kế hoạch **Đang thực hiện** có `date_start <= hiện tại` và `date_end` trống hoặc `>= hiện tại`, cùng Nhà xưởng + Chuyền của máy. Kế hoạch chỉ được tìm lúc đăng nhập và quét RFID. Phải ra đúng một kế hoạch: không có thì kiosk báo "Không tìm thấy Kế hoạch KCS đang thực hiện"; nhiều kế hoạch chồng thời gian trên cùng Chuyền thì báo lỗi kèm tên các kế hoạch.

### Enrollment (đăng ký terminal lần đầu)

Vào menu **SQC › Kiosk › Tạo mã đăng ký terminal**, chọn Danh mục rồi tạo mã - mã dạng key `KCS-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX` (tiền tố theo Danh mục, 25 ký tự ngẫu nhiên không gồm 0/O/1/I/L, ~124 bit) chỉ hiển thị plaintext đúng một lần (chỉ hash được lưu trong DB) và hết hạn sau 10 phút. Mã dùng một lần. Khi nhập, không phân biệt hoa/thường, bỏ qua dấu `-`/khoảng trắng và có thể bỏ tiền tố danh mục (server thử ghép từng tiền tố KCS/SC); mã dạng cũ `KCS-XXXX-XXXX` còn hạn vẫn dùng được. Terminal nhập mã tại `/sqc-kiosk/connect`; thành công thì nhận cookie terminal và chuyển sang `/sqc-kiosk`. Tra các mã đã dùng và thiết bị được tạo tại **Kiosk › Đăng ký thiết bị › Lịch sử đăng ký**. Category của Device luôn lấy từ Enrollment Code trong DB, không bao giờ tin dữ liệu client gửi lên.

### Physical Terminal Identity

Cookie `sqc_terminal_token` (secret ngẫu nhiên, chỉ lưu SHA-256 hash trong DB, `httponly`, sống 1 năm) là thứ duy nhất xác thực terminal. UUID trên URL (`/kcs-kiosk/<UUID>`, `/api/kcs-kiosk/<action>/<UUID>`) chỉ để định tuyến theo hợp đồng frontend, **không phải mật khẩu**: mọi trang/API kiểm cookie phải thuộc đúng thiết bị có UUID đó. Không có cookie hoặc UUID không khớp → API trả `401` với `code: "terminal_required"`; trang `/kcs-kiosk/<UUID khác>` tự chuyển về UUID của terminal, chưa có cookie thì về `/sqc-kiosk/connect`.

Cookie là cache tiện lợi, **không phải** identity vĩnh viễn của thiết bị vật lý. Nếu cookie mất (clear cookie, reset profile, cài lại Windows...), terminal bị coi là chưa đăng ký và phải enroll lại bằng mã mới, tạo Device record mới; Device cũ vẫn còn trong DB để quản lý thủ công (lưu trữ để trả suất). Đây là giới hạn của kiến trúc thuần browser, cố tình không dùng fingerprinting (MAC/CPU/disk/canvas) để né.

- **Vô hiệu hóa terminal**: khóa tạm, KHÔNG xóa cookie, lưu trạng thái trước khi khóa để **Kích hoạt** là chạy lại ngay.
- **Thanh lý / Ngừng hoạt động**: đóng phiên đang mở và thu hồi hash credential terminal, cookie cũ không xác thực được nữa; UUID vẫn giữ để bảo toàn lịch sử.
- **Lưu trữ (archive)**: thu hồi hẳn thiết bị và trả suất của danh mục.

### Nhân viên đăng nhập Kiosk

Nhân viên kiosk là model **Nhân viên KCS** (`t4.sqc.employee`, thuộc module `t4_sqc` — `t4_sqc_kios` chỉ quản lý thiết bị; menu SQC › KCS › Nhân viên KCS), không cần tài khoản Odoo. Chỉ nhập Họ tên, Email, SĐT và Quyền (Nhân viên KCS / Nhân viên Sửa chữa); khi lưu hệ thống tự tạo Mã nhân viên 10 số (unique), PIN 6 số (lưu hash, hiện một lần tới khi bấm "Đã giao PIN") và một `hr.employee` đi kèm. Đăng nhập kiosk = Mã + PIN; sai PIN 5 lần khóa 5 phút (quản lý bấm **Mở khóa**; quên PIN thì **Cấp lại PIN**). Quyền phải khớp loại terminal (`terminal_type` kcs/repair). Lượt kiểm tra / Kết quả KCS ghi `employee_id` = hr.employee của nhân viên; `inspector_id` (res.users) để trống nếu hr.employee đó không gắn user.

### Phiên đăng nhập trên thiết bị

Bản ghi `t4.sqc.kiosk.device.session` là nguồn sự thật về "ai đang dùng máy nào". Phiên Odoo (cookie `session_id`) chỉ giữ id của bản ghi đó; mọi API kiosk kiểm tra lại bản ghi ở mỗi request, nên đóng bản ghi là thu hồi phiên ngay lập tức.

- Mỗi nhân viên và mỗi thiết bị có tối đa **1 phiên đang mở** (unique index một phần trong DB).
- Nhân viên đang có phiên còn hạn ở máy A **bị chặn** đăng nhập ở máy B (HTTP 409).
- Người khác đăng nhập trên cùng máy -> phiên cũ đóng với lý do `replaced`.
- Không hoạt động quá `t4_sqc_kios.session_timeout_minutes` phút (System Parameter, mặc định 30) -> phiên hết hạn: đóng ngay ở request kế tiếp, và cron **SQC Kiosk: Đóng phiên nhân viên hết hạn** chạy mỗi 5 phút đóng hàng loạt các phiên quá hạn.
- Quản lý có thể **Buộc đăng xuất** trên form thiết bị hoặc trong **Lịch sử › Lịch sử phiên đăng nhập**. Vô hiệu hóa thiết bị cũng đóng phiên đang mở.
- API trả `401` với `code: "session_expired"` khi phiên không còn hợp lệ; màn hình kiosk tự quay về trang đăng nhập.
- Lượt KCS đang dở khi phiên bị đóng vẫn ở `in_progress`; quét lại đúng RFID sẽ mở lại lượt đó.

### Quy trình KCS

Trong **Tài liệu KCS**: tab tiêu chí dùng để tạo Document line (Category, Lỗi, Vị trí kiểm tra, Hướng dẫn). Kiosk luôn hiển thị toàn bộ lỗi đang sử dụng trong hệ thống; Document line (nếu có) chỉ cung cấp vị trí/hướng dẫn cho lỗi tương ứng. Ảnh mặt trước / mặt sau của Tài liệu KCS là canvas để đánh dấu lỗi.

### Tham số hệ thống (Settings › Technical › System Parameters)

| Key | Ý nghĩa | Mặc định |
|---|---|---|
| `t4_sqc_kios.session_timeout_minutes` | Phút không thao tác thì hết phiên | 30 |
| `t4_sqc_kios.connection_online_minutes` | Hoạt động trong vòng số phút này = Online | 6 |
| `t4_sqc_kios.connection_offline_minutes` | Lâu hơn số phút này = Offline (ở giữa = Cảnh báo) | 15 |
| `t4_sqc_kios.rfid_gateway_url` | URL gateway mặc định cho máy mới | `http://127.0.0.1:8090` |
| `kcs_min_seconds` (`t4.sqc.config` của `t4_sqc`) | KCS nhanh hơn số giây này thì hỏi xác nhận | 0 = tắt |

## API runtime

Trang và API theo hợp đồng frontend của nhánh `test` (có UUID trên URL); thiết bị luôn xác định bằng cookie terminal và UUID phải khớp cookie (`401 terminal_required` nếu không). Body JSON, lỗi trả `{"ok": false, "error": "<thông điệp tiếng Việt>"}`.

Trang:

- `/sqc-kiosk`: có cookie hợp lệ và thiết bị đang sử dụng → chuyển tới `/kcs-kiosk/<UUID>`; thiết bị ở trạng thái khác → trang thông báo trạng thái và tự kiểm tra lại; chưa có cookie hợp lệ (bao gồm UUID/token đã thu hồi khi thanh lý) → `/sqc-kiosk/connect`.
- `/kcs-kiosk/<uuid>`: màn hình KCS hard-code (`#sqc_kiosk_root` có `data-device-uid`).
- `/sqc-kiosk/connect` (alias `/kiosk/connect`): trang đăng ký terminal.
- `POST /api/sqc-kiosk/enroll` (alias `/api/kiosk/enroll`): nhập enrollment code, tạo Device mới + cookie terminal, trả `{redirect_url: "/sqc-kiosk", device_uid}`. Lỗi: `400` mã không hợp lệ/hết hạn, `409` (`code: "capacity_full"`) danh mục đã đủ máy.

API `/api/kcs-kiosk/`:

- `GET context/<uuid>`: context Plan/Product/Document của thiết bị; chưa đăng nhập chỉ trả `authenticated: false`, `uuid`, `setup_state` (luôn `connected`), `pairing_state`, `available`, `status`, `status_label`.
- `POST setup/<uuid>`: giữ cho client cũ; terminal đã đăng ký bằng mã nên luôn trả `setup_state: "connected"`, body bị bỏ qua.
- `POST heartbeat/<uuid>`: kiosk kiểm tra quyền sử dụng và trạng thái thiết bị mỗi 15 giây; API nghiệp vụ từ chối thiết bị không ở `in_use`.
- `POST login/<uuid>` (`{code, password}` hoặc `{code, pin}`), `POST logout/<uuid>`: đăng nhập/đăng xuất bằng Mã nhân viên + PIN; `409` nếu nhân viên đang ở máy khác.
- `POST rfid/scan/<uuid>` (`{timeout_seconds}`, 1–30, mặc định 8): đọc một EPC thật từ RFID Gateway.
- `POST rfid/<uuid>` (`{rfid, confirm_short_duration?}`): RFID lần 1 → `mode: "start"`; lần 2 → `mode: "confirm_duration"` (KCS quá nhanh) hoặc `mode: "saved"`.
- `POST check/<check_id>` (`{kiosk_uuid, has_defect, quantity, location, location_points, note, image}`): lưu lỗi và vị trí lỗi.
- `GET state/<uuid>`: khôi phục / đồng bộ lượt KCS đang chạy.
- `GET document-image/<uuid>?side=front|back`: ảnh canvas, ưu tiên tài liệu của lượt KCS đang chạy.
- `GET history/<uuid>?q=<rfid>`: lịch sử KCS của thẻ theo Plan hiện tại.
- `POST finish/<inspection_id>`, `POST repair/<inspection_id>/complete`: giữ cho client cũ, UI không dùng.

Không còn các route không có UUID (`/sqc_kiosk`, `/api/sqc_kiosk/*`) và proxy `rfid-hardware/*`.

## Nâng cấp từ bản `test` (19.0.1.5.5 → 19.0.1.6.0)

Một migration duy nhất `migrations/19.0.1.6.0` (pre + post), chạy khi `-u t4_sqc,t4_sqc_kios` trên DB đang cài bản `test`:

- Xóa cột cũ trên thiết bị (`plan_id`, `product_tmpl_id`, `product_id`, `pairing_code_hash`, `pairing_expires_at`, `last_operator_id`) và `auth_code` plaintext.
- Máy chưa có Loại terminal → **KCS** (bản cũ chỉ có màn hình KCS); gán Danh mục KCS/SC theo loại; nâng Số lượng máy tối đa nếu số máy cũ vượt mặc định.
- Máy đã cấu hình (Sẵn sàng / Vô hiệu hóa, có Xưởng + Chuyền) → **Đang sử dụng** để đăng nhập được ngay; máy Vô hiệu hóa nhớ trạng thái trước là Đã cấu hình.
- Mã đăng ký cũ: trạng thái suy ra từ đã dùng / thu hồi / hết hạn, danh mục KCS.
- "Nhân viên đăng nhập cuối" chuyển từ res.users sang Nhân viên KCS nếu tìm được; Heartbeat cuối xóa trắng; ghi bổ sung sự kiện "Đăng ký" vào Lịch sử thiết bị.

## Phụ thuộc

base, web, website, hr, stock, mrp, **t4_sqc**. RFID: HTTP tới **t4_sqc_terminal**. Nhóm quyền **KCS Kiosk Manager**: thấy app Kiosk, quản lý thiết bị / danh mục / mã đăng ký / nhân viên KCS; Lịch sử thiết bị chỉ đọc.
