# Tài liệu Frontend Kiosk KCS (`t4_sqc_kios`)

Tài liệu mô tả phần giao diện kiosk chạy trên trình duyệt của thiết bị KCS: cấu trúc file, luồng màn hình, trạng thái, các API frontend gọi và quy ước dữ liệu. Nội dung dựa trên code `t4_sqc_kios` (Odoo 19), version `19.0.1.6.0`.

> Dữ liệu cần từ đầu đọc RFID (EPC, TID, ...) xem file riêng: `README_RFID_TERMINAL.md`.

---

## 1. Tổng quan

> **Ranh giới API khi bàn giao:** Frontend kiosk chỉ làm việc với các API dưới `/api/kcs-kiosk/*`. Frontend **không gọi trực tiếp** RFID Gateway/đầu đọc UHF. Các API như `/scan`, `/mode/answer`, `/read/epc` (nếu có) là giao tiếp nội bộ giữa Odoo và RFID Gateway, không phải API mà frontend hoặc Terminal cần gọi trực tiếp.

> **RFID hiện tại:** flow nghiệp vụ dùng **EPC** làm giá trị định danh RFID. TID chưa được frontend sử dụng trong flow hiện tại. Nếu Terminal bổ sung TID, cần thống nhất lại contract trước khi sửa frontend/backend.

- Kiosk là một trang web **hard-code** (HTML sinh bằng JavaScript thuần, không dùng OWL, không dùng Screen Builder), chạy tại `/kcs-kiosk/<UUID>`.
- Trang là `auth='public'`. Phiên đăng nhập nhân viên lưu trong **session Odoo** (cookie), không lưu ở trình duyệt.
- UUID trên URL chỉ để định tuyến, **không phải mật khẩu**: mọi trang/API kiểm cookie terminal `sqc_terminal_token` phải thuộc đúng thiết bị có UUID đó. Không có cookie hoặc UUID không khớp → API trả `401` `{"ok": false, "code": "terminal_required"}`; trang `/kcs-kiosk/<UUID khác>` tự chuyển về UUID của terminal.
- Frontend **không gọi trực tiếp** đầu đọc RFID. Trình duyệt gọi Odoo, Odoo gọi RFID Gateway.
- Dữ liệu KCS (Plan, Tài liệu, Lỗi, Inspection, Result) thuộc module `t4_sqc`. `t4_sqc_kios` chỉ cung cấp giao diện và controller `/api/kcs-kiosk/*`.

```
Trình duyệt kiosk ──► Odoo t4_sqc_kios ──► RFID Gateway ──► Đầu đọc UHF
 (kcs_kiosk_app.js)   (/api/kcs-kiosk/*)
```

---

## 2. Cấu trúc file frontend

| File | Vai trò |
| :--- | :--- |
| `views/sqc_kiosk_templates.xml` | Template `kcs_kiosk_page` (trang kiosk) và `kiosk_terminal_page` (đăng ký / bị vô hiệu / chờ cấu hình). Nạp `web.assets_frontend` |
| `static/src/kiosk/kcs_kiosk_app.js` | Toàn bộ logic kiosk: state, render, gọi API |
| `static/src/kiosk/kcs_kiosk_app.scss` | Giao diện kiosk (class tiền tố `sqc-kiosk-*`, `sqc-canvas-*`, `sqc-product-*`) |
| `static/src/kiosk/kcs_kiosk_app.xml` | Template OWL rỗng (`t4_sqc_kios.KcsKioskApp`), hiện không dùng |
| `static/src/kiosk/terminal_connect.js` | Form nhập **mã đăng ký** terminal, gọi `POST /api/sqc-kiosk/enroll` |
| `static/src/launcher/kiosk_launcher.*` | Màn hình trong **Backend Odoo** cho quản trị viên: hiện URL kiosk và nút sao chép (`/sqc-kiosk`) |

Điểm vào của trang kiosk là phần tử:

```html
<div id="sqc_kiosk_root" data-device-uid="<UUID>" data-kiosk-id="<id>"></div>
```

`kcs_kiosk_app.js` đọc `data-device-uid` làm `deviceUid` cho mọi lời gọi API.

---

## 3. Các URL và luồng vào kiosk

| URL | Mô tả |
| :--- | :--- |
| `/sqc-kiosk/connect` (hoặc `/kiosk/connect`) | Nhập mã đăng ký để ghép terminal (trình duyệt) với hệ thống |
| `/sqc-kiosk` | Có cookie terminal hợp lệ thì redirect sang `/kcs-kiosk/<UUID>`; chưa có thì về `/sqc-kiosk/connect`; bị vô hiệu thì hiện thông báo (cookie được giữ để kích hoạt lại) |
| `/kcs-kiosk/<UUID>` | Màn hình KCS |

Cookie terminal: tên `sqc_terminal_token`, `httponly`, `SameSite=Lax`, sống 1 năm. Server chỉ lưu **hash SHA-256** của token.

---

## 4. Các màn hình và luồng trạng thái

```
Khởi động (start())
   │  GET /context/<uuid>
   ├─ setup_state ≠ connected ──► Màn THIẾT LẬP KIOSK ──(POST /setup)──► Đăng nhập
   ├─ pairing_state = disabled ──► Màn lỗi "Kiosk đang bị vô hiệu hóa"
   ├─ chưa đăng nhập ──────────► Màn ĐĂNG NHẬP NHÂN VIÊN KCS
   └─ đã đăng nhập ────────────► Màn KCS
                                    │
              ┌─────────────────────┴───────────────────────┐
              │ locked = true (chưa có lượt KCS)           │
              │  checklist hiện nhưng không tương tác       │
              │  nút: "QUÉT RFID SẢN PHẨM"                  │
              └──────────── quét RFID lần 1 ───────────────┘
                                    │  mode = start
              ┌─────────────────────▼───────────────────────┐
              │ locked = false (đang KCS)                   │
              │  tick lỗi, bấm áo, xem lịch sử, đếm giờ     │
              │  nút: "QUÉT RFID LẦN 2 / LƯU KẾT QUẢ"       │
              └──────────── quét RFID lần 2 ───────────────┘
                   │ mode = confirm_duration  → hỏi xác nhận
                   │ mode = saved             → về màn locked
```

Khi tải lại trang, nếu session còn lượt KCS đang chạy (`locked === false`), frontend gọi `GET /state/<uuid>` để **khôi phục** lượt đó.

### 4.1. Màn đăng nhập
- Nhập `Mã nhân viên` (10 số) và `PIN` (6 số) của **Nhân viên KCS** (`t4.sqc.employee`, menu SQC › KCS › Nhân viên KCS). Sai PIN 5 lần khóa 5 phút; nhân viên KCS chỉ vào terminal KCS, nhân viên Sửa chữa chỉ vào terminal Sửa chữa.
- Nhấn Enter ở ô mật khẩu cũng đăng nhập.

### 4.2. Màn KCS (hai khu vực)
- **Trái – DANH SÁCH LỖI**: checklist toàn bộ lỗi đang dùng, nhóm theo Category. Có thể đổi thành **LỊCH SỬ LỖI** khi bấm biểu tượng đồng hồ.
- **Phải – VỊ TRÍ KIỂM TRA**: ảnh sản phẩm mặt trước / mặt sau (nếu Tài liệu KCS có), để bấm đánh dấu vị trí lỗi.
- **Trên cùng**: tiêu đề, bộ đếm giờ (chỉ khi `locked = false`), nút quét RFID.
- **Header**: mã SKU, nút lịch sử, avatar nhân viên (dropdown có Đăng xuất).
- **Chân trang**: dòng thông báo `#kiosk_message` (kết quả thao tác và lỗi).
- Nếu đã từng KCS sản phẩm này, hiện banner **KẾT QUẢ KCS TRƯỚC**; các lỗi cũ đã được tick sẵn để kiểm tra lại.

---

## 5. State phía frontend

Đối tượng `state` trong `kcs_kiosk_app.js`:

| Trường | Ý nghĩa |
| :--- | :--- |
| `employee` | Nhân viên đăng nhập `{id, name, avatar}` |
| `context` | Dữ liệu cấu hình kiosk (mục 7.1) |
| `inspection` | Lượt KCS đang chạy (mục 7.2), `null` nếu chưa quét lần 1 |
| `locked` | `true` khi chưa có lượt KCS: khóa mọi tương tác lên checklist và ảnh |
| `busy` | Đang chờ API; chặn thao tác chồng nhau |
| `activeCheckId` | Lỗi đang được chọn để nhận vị trí mới trên ảnh |
| `previousResult` | Kết quả KCS gần nhất của cùng RFID (nếu có) |
| `lastScannedRfid` | RFID vừa đọc, hiển thị trong thông báo |
| `historyOpen`, `history` | Trạng thái và dữ liệu panel lịch sử |
| `timer` | `{elapsed, syncedAt, minSeconds}` cho bộ đếm giờ |

---

## 6. Quy tắc tương tác

### 6.1. Tick lỗi và đánh dấu vị trí
- Ban đầu các lỗi chưa có kết quả. Việc chọn một lỗi chỉ thay đổi trạng thái trên frontend và **không gọi API**.
- Khi thêm/xóa vị trí lỗi hoặc bỏ ghi nhận lỗi, frontend mới gọi `POST /check/<check_id>` để lưu trạng thái. Không có API PASS riêng.
- Bấm một dòng lỗi:
  - Dòng chưa active → chuyển thành active (chỉ đổi state, **không gọi server**). Lỗi active trước đó vẫn giữ nguyên dấu X.
  - Dòng đang active → bỏ chọn: gọi `POST /check/<id>` với `has_defect=false` và `location_points=[]` (xóa mọi vị trí của lỗi đó).
- Bấm lên ảnh sản phẩm:
  - Đã có lỗi active → thêm một điểm, gọi `POST /check/<id>` với `has_defect=true` và danh sách điểm mới.
  - Chưa có lỗi active → mở modal **CHỌN LỖI CHO VỊ TRÍ NÀY**; chọn xong thì tiếp tục như trên.
- Bấm vào dấu `×` → xóa đúng điểm đó. Nếu lỗi hết điểm, gọi lại với `has_defect=false`.
- Sau mỗi thay đổi, frontend gọi `GET /state/<uuid>` để đồng bộ lại toàn bộ lượt KCS rồi render lại.

### 6.2. Tọa độ vị trí lỗi
`location_points` là mảng:

```json
[{"x": 42.1234, "y": 18.5, "side": "front"}]
```

- `x`, `y`: **phần trăm (0–100)** so với kích thước ảnh, làm tròn 4 chữ số thập phân, nên không phụ thuộc kích thước hiển thị.
- `side`: `"front"` hoặc `"back"` (mọi giá trị khác coi là `front`).
- Frontend còn gửi `location` là chuỗi mô tả dạng `(42.1234%, 18.5%), ...` và `quantity = số điểm`.

### 6.3. Bộ đếm giờ KCS
- Lúc `start` và mỗi lần `state`, server trả `elapsed_seconds` và `min_seconds`.
- Frontend tự đếm bằng `performance.now()` (cập nhật mỗi 250 ms), nên **không phụ thuộc đồng hồ thiết bị**.
- Khi chưa đủ `min_seconds` (mặc định 30 giây, cấu hình `kcs_min_seconds`): hiện "Còn Ns"; đủ thì chuyển sang "Đã đủ thời gian tối thiểu".
- Quét lần 2 khi chưa đủ thời gian → server trả `mode = confirm_duration`, frontend hiện modal **CẢNH BÁO THỜI GIAN KCS** với 2 lựa chọn "Xác nhận lưu" / "Tiếp tục KCS".

### 6.4. Lịch sử KCS
- Chỉ mở được khi đã có lượt KCS và không bị khóa.
- Gọi `GET /history/<uuid>?q=<serial>`; server trả mới → cũ, frontend đảo lại để hiện **KCS Lần 1 → Lần N**.
- Các lỗi trùng tên được gộp và cộng số lượng (ví dụ "Chỉ thừa: 4").

### 6.5. Chống chạm đúp trên màn hình cảm ứng
Hàm `addTapListener` xử lý ở `touchend` + `preventDefault()` để chặn click "ma", và bỏ qua mọi lần bấm cách lần trước dưới **400 ms**. Mọi vùng tương tác chính (dòng lỗi, ảnh) phải dùng hàm này thay vì `onclick` thuần.

---

## 7. Dữ liệu frontend nhận

### 7.1. `context` (từ `GET /context/<uuid>` và `POST /login/<uuid>`)

```json
{
  "kcs_min_seconds": 30,
  "kiosk":   {"id": 1, "name": "...", "uuid": "...", "factory": "", "line": "",
              "location": "", "setup_state": "connected", "pairing_state": "ready"},
  "plan":    {"id": 1, "name": "", "factory": "", "line": "",
              "date_start": "", "date_end": "", "state": ""},
  "product": {"template_id": 1, "template_name": "", "variant_id": 1,
              "variant_name": "", "sku": ""},
  "document": {"id": 1, "name": "", "line_count": 0,
               "image_url": "", "image_url_front": "", "image_url_back": ""},
  "documents": [ /* như document, kèm variant_id */ ],
  "checks": [],
  "operator": {"id": 1, "name": "", "code": false}
}
```

- Ảnh dùng URL `/api/kcs-kiosk/document-image/<uuid>?side=front|back&v=<version>`; `v` được frontend dùng làm **cache-buster** để tránh trình duyệt sử dụng ảnh cũ; backend không cần xử lý giá trị này.
- Khi chưa đăng nhập, `GET /context` chỉ trả `authenticated:false`, `setup_state` (luôn `connected`), `pairing_state`, `uuid`. Frontend dựa vào `pairing_state`: `unconfigured` = chờ quản trị viên setup, `disabled` = bị vô hiệu hóa.

### 7.2. `inspection` (từ `rfid` mode `start` và `GET /state`)

```json
{
  "id": 1, "name": "", "serial_number": "<RFID>", "state": "in_progress",
  "plan": {"id": 1, "name": ""}, "document": {"id": 1, "name": ""},
  "product": {"id": 1, "name": "", "sku": ""},
  "date_start": "YYYY-MM-DD HH:MM:SS", "duration_seconds": 0,
  "current_phase_id": 1, "phase_count": 1, "done_phase_count": 0,
  "elapsed_seconds": 12.3, "min_seconds": 30,
  "phases": [{ "id": 1, "phase": {"id":1,"code":"","name":""}, "state": "",
               "round_no": 1, "counts": {"total":0,"pending":0,"pass":0,"fail":0},
               "checks": [ /* chỉ phase hiện tại mới có checks */ ] }]
}
```

Frontend lấy checklist từ `phases[current_phase_id].checks` (hàm `currentChecks()`).

### 7.3. `check`

| Trường | Ghi chú |
| :--- | :--- |
| `id` | Dùng cho `POST /check/<id>` |
| `result` | `pass` / `fail` / (chưa trả lời) |
| `defect` | `{id, code, name}` – tên hiển thị trên checklist |
| `category` | `{id, name}` hoặc `false`. Dùng để nhóm; không có thì vào nhóm "LỖI KHÁC" |
| `severity` | `{id, name, color}` hoặc `false` |
| `quantity`, `location`, `location_points`, `note` | Thông tin vị trí đã lưu |
| `instruction`, `check_location`, `check_location_code` | Hướng dẫn và vị trí kiểm tra theo Tài liệu KCS |

### 7.4. `result` (dùng cho `previous_result` và lịch sử)

`id, name, serial_number, overall_result (pass|fail), inspect_time, kcs_start_time, kcs_end_time, duration_seconds, inspector, defect_count, defects[]`. Mỗi `defects[]` có `name, location_points, note, is_defect, quantity`. Frontend chỉ hiển thị các dòng có `is_defect !== false`.

---

## 8. API frontend gọi

### 8.1. Ranh giới giao tiếp

Có hai lớp giao tiếp riêng biệt và không nên nhầm lẫn:

```text
┌──────────────────┐       /api/kcs-kiosk/*       ┌──────────────────┐
│  Frontend Kiosk  │ ──────────────────────────► │   Odoo / Kiosk   │
│  (Browser)       │ ◄────────────────────────── │  t4_sqc_kios      │
└──────────────────┘                             └────────┬─────────┘
                                                           │
                                                           │ API nội bộ
                                                           ▼
                                                  ┌──────────────────┐
                                                  │  RFID Gateway    │
                                                  └────────┬─────────┘
                                                           │
                                                           ▼
                                                  ┌──────────────────┐
                                                  │ RFID Reader UHF  │
                                                  └──────────────────┘
```

- **Frontend/Backend contract:** các API trong bảng bên dưới.
- **Odoo/RFID contract:** Odoo kiosk gọi RFID Gateway; frontend không phụ thuộc trực tiếp vào endpoint của Gateway.
- Terminal chỉ cần cung cấp/duy trì RFID Gateway theo contract đã thống nhất với backend; không cần thay đổi API frontend.

### 8.2. Sequence flow chính

```text
Frontend Kiosk      t4_sqc_kios        RFID Gateway        t4_sqc
     │                   │                   │                │
     │ POST /rfid/scan   │                   │                │
     ├──────────────────►│                   │                │
     │                   │ đọc RFID           │                │
     │                   ├──────────────────►│                │
     │                   │◄──────────────────┤                │
     │◄──────────────────┤ EPC               │                │
     │                   │                   │                │
     │ POST /rfid        │                   │                │
     ├──────────────────►│──────────────────────────────────►│
     │                   │                   │   tạo/đọc       │
     │                   │                   │   inspection     │
     │◄──────────────────┤◄──────────────────────────────────┤
     │                   │                   │                │
     │ POST /check/:id   │                   │                │
     ├──────────────────►│──────────────────────────────────►│
     │◄──────────────────┤ check             │                │
     │                   │                   │                │
     │ GET /state        │                   │                │
     ├──────────────────►│──────────────────────────────────►│
     │◄──────────────────┤ inspection/state  │                │
```

> Sau mỗi thay đổi của check, frontend có thể gọi `GET /state/<uuid>` để lấy lại toàn bộ lượt KCS và render theo dữ liệu server. Vì vậy frontend không yêu cầu `/check` phải trả về toàn bộ inspection.


Tất cả dưới `/api/kcs-kiosk`, dùng `credentials: 'same-origin'`, body JSON. Lỗi trả dạng `{"ok": false, "error": "<thông điệp tiếng Việt>"}`; frontend hiển thị nguyên `error` lên màn hình.

| Method | API | Chức năng | Dữ liệu đưa vào | Dữ liệu backend trả lại |
| :---: | :--- | :--- | :--- | :--- |
| GET | `/context/<uuid>` | Lấy cấu hình + trạng thái đăng nhập | UUID kiosk | Kiosk, plan, product, document, employee, trạng thái |
| POST | `/setup/<uuid>` | Giữ cho client cũ: terminal đăng ký bằng mã nên luôn đã kết nối | (bỏ qua) | `setup_state: "connected"`, `pairing_state` |
| POST | `/heartbeat/<uuid>` | Gửi ~5 phút/lần; chỉ ghi nhận Online khi còn phiên nhân viên | Không có | `authenticated`, `pairing_state` |
| POST | `/login/<uuid>` | Đăng nhập nhân viên | `code`, `password` (hoặc `pin`) | Nhân viên + context |
| POST | `/logout/<uuid>` | Đăng xuất | Không có | `ok` |
| POST | `/rfid/scan/<uuid>` | Yêu cầu Odoo đọc một RFID từ Gateway | `timeout_seconds` (mặc định 8, giới hạn 1–30) | EPC + thông tin đọc |
| POST | `/rfid/<uuid>` | Bắt đầu/kết thúc lượt KCS | EPC + `confirm_short_duration?` | `mode` + inspection/result |
| POST | `/check/<check_id>` | Lưu lỗi và vị trí lỗi | `kiosk_uuid`, `has_defect`, `quantity`, `location`, `note`, `image`, `location_points` | Check đã cập nhật |
| GET | `/state/<uuid>` | Khôi phục / đồng bộ lượt KCS | UUID kiosk | Inspection hiện tại + trạng thái |
| GET | `/history/<uuid>?q=` | Lấy lịch sử KCS | SKU/RFID | Danh sách kết quả |
| GET | `/document-image/<uuid>?side=` | Lấy ảnh sản phẩm | `side=front|back`, `v?` | Ảnh nhị phân |

Chi tiết `POST /rfid/<uuid>`:

- **Quét lần 1** (chưa có lượt): tạo `t4.sqc.inspection`, trả `mode: "start"`, `inspection`, `previous_result` (nếu có).
- **Quét lần 2** (đã có lượt): RFID phải **trùng** lần 1, nếu không trả lỗi "RFID kết thúc không trùng với RFID lúc bắt đầu". Đủ thời gian → chốt và tạo `t4.sqc.result`, trả `mode: "saved"`, `result`, `duration_seconds`. Chưa đủ thời gian → `mode: "confirm_duration"` (gửi lại với `confirm_short_duration: true` để lưu).
- Nếu RFID chưa có `stock.lot` thì server **tự tạo**; nếu RFID đã gắn cho sản phẩm khác thì báo lỗi.

### API tồn tại nhưng frontend hiện không gọi

| Endpoint | Ghi chú |
| :--- | :--- |
| `POST /finish/<inspection_id>` | Hoàn tất công đoạn; luồng hiện tại chốt bằng quét RFID lần 2 |
| `POST /repair/<inspection_id>/complete` | Hoàn tất Repair (luồng phụ cũ) |

---

## 9. Cấu hình để kiosk chạy

| Cấu hình | Nơi đặt | Ghi chú |
| :--- | :--- | :--- |
| Thiết bị (Nhà xưởng, Chuyền, Vị trí) | **Kiosk › Thiết bị** | Kế hoạch KCS không gắn vào thiết bị: lấy kế hoạch **Đang thực hiện** đúng Xưởng + Chuyền và đang trong khoảng thời gian. Máy phải "Chuyển sang sẵn sàng" và "Đưa vào sử dụng" mới đăng nhập được |
| Nhân viên KCS (Họ tên, Quyền) | **SQC › KCS › Nhân viên KCS** (`t4_sqc`) | Tự sinh Mã 10 số + PIN 6 số, không cần tài khoản Odoo |
| URL RFID Gateway | Trường `rfid_gateway_url` trên kiosk, hoặc tham số hệ thống `t4_sqc_kios.rfid_gateway_url` | Mặc định `http://127.0.0.1:8090`. Virtual Device dùng cổng `8091` |
| Thời gian KCS tối thiểu | Cấu hình `kcs_min_seconds` của `t4_sqc` | Mặc định 30 giây |
| Hình sản phẩm | **Tài liệu KCS** (ảnh mặt trước / mặt sau) | Thiếu ảnh thì canvas hiện "Chưa có hình ảnh sản phẩm" |
| Mã đăng ký terminal | Wizard enrollment trong Backend | Dùng ở `/sqc-kiosk/connect` |

---

## 10. Lưu ý khi sửa frontend

- **Escape HTML**: mọi dữ liệu từ server đưa vào `innerHTML` phải qua `esc()`. Tên lỗi, tên sản phẩm, thông báo đều là dữ liệu người dùng nhập.
- **Render toàn bộ**: `renderInspectionScreen()` dựng lại toàn bộ màn hình (kể cả sau mỗi lần chạm). Không giữ tham chiếu DOM lâu dài; gắn lại sự kiện qua các hàm `bind*()` trong lần render.
- **Một yêu cầu một lúc**: các thao tác ghi dùng cờ `state.busy` để tránh gửi chồng. Khi thêm thao tác mới, phải bật/tắt cờ này trong `try/finally`.
- **Thời gian**: không dùng đồng hồ thiết bị cho nghiệp vụ. Thời gian bắt đầu, kết thúc và khoảng thời gian do server tính. Chuỗi thời gian server trả là `YYYY-MM-DD HH:MM:SS` (UTC theo Odoo); hàm `dateText()` chỉ đổi định dạng chứ **không đổi múi giờ**.
- **Hai controller trùng URL**: `t4_sqc` đã ngắt import controller `/api/kcs-kiosk/*` cũ; chỉ `t4_sqc_kios` được phép đăng ký các route này.
- **Dữ liệu RFID**: frontend hiện chỉ đọc `scan.epc || scan.rfid`. Khi terminal bổ sung TID, cần sửa `handleRfid()` (xem `README_RFID_TERMINAL.md`).
