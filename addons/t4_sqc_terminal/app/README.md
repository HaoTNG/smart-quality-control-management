# Hướng dẫn Khởi chạy & Gọi API Python Backend (`/app`)

Tài liệu hướng dẫn chi tiết cách khởi chạy server thuần REST/WebSocket API (không giao diện UI) và lệnh gọi tất cả các API hiện có.

---

## 🚀 1. Hướng dẫn Khởi chạy Server API

### Bước 1: Biên dịch Thư viện C (nếu chưa build)
```bash
cd /home/pd/T4Tek/demo_UHF/output
make
```

### Bước 2: Khởi chạy Pure Hardware API Gateway Server
Chạy server mở cổng trên toàn bộ giao diện mạng `0.0.0.0` tại port `8090`:
```bash
sudo .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090
```

> **Lưu ý**: Cần `sudo` để ứng dụng có quyền truy cập trực tiếp cổng `/dev/hidraw*` trên Linux.

---

## 🔗 2. Truy cập Nhanh trên Trình duyệt Web (Browser)

Sau khi khởi chạy server, bạn có thể gõ trực tiếp các liên kết sau vào thanh địa chỉ trình duyệt để kiểm tra kết quả ngay lập tức:

- 📊 **Tài liệu Swagger Auto-Docs (Tự động test API)**: [http://0.0.0.0:8090/docs](http://0.0.0.0:8090/docs)
- 🖥️ **Client Simulator Demo (Mô phỏng Client gọi API)**: [http://0.0.0.0:8090/demo](http://0.0.0.0:8090/demo)
- 📌 **Kiểm tra trạng thái đầu đọc**: [http://0.0.0.0:8090/status](http://0.0.0.0:8090/status)
- 🏷️ **Đọc EPC thẻ RFID**: [http://0.0.0.0:8090/read/epc](http://0.0.0.0:8090/read/epc)
- 🆔 **Đọc Chip TID thẻ RFID**: [http://0.0.0.0:8090/read/tid](http://0.0.0.0:8090/read/tid)
- 💾 **Đọc User Memory thẻ**: [http://0.0.0.0:8090/read/user](http://0.0.0.0:8090/read/user)

---

## 📋 3. Danh sách Chi tiết Tất cả các API & Lệnh `curl` Mẫu

### 1️⃣ Lấy Trạng thái Hệ thống (Get Status)
- **Phương thức**: `GET`
- **URL**: `http://0.0.0.0:8090/status` (hoặc `http://0.0.0.0:8090/api/status`)
- **Mô tả**: Trả về thông tin kết nối, WorkMode, trạng thái quét, còi bíp và công suất dBm.
- **Lệnh `curl`**:
  ```bash
  curl http://0.0.0.0:8090/status
  ```
- **Response Mẫu**:
  ```json
  {
    "connected": true,
    "mode": "answer",
    "inventory_running": false,
    "buzzer": false,
    "power_dbm": 15
  }
  ```

---

### 2️⃣ Đọc Memory Bank Gen2 của Thẻ (Read Memory)
- **Phương thức**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8090/read/{bank}`
- **Tham số `{bank}`**: `epc`, `tid`, hoặc `user`
- **Query Params (tùy chọn)**: `words` (số word đọc, mặc định 6), `word_pointer` (vị trí offset).
- **Lệnh `curl` mẫu**:
  ```bash
  # Đọc Bank EPC
  curl http://0.0.0.0:8090/read/epc

  # Đọc Bank TID
  curl http://0.0.0.0:8090/read/tid

  # Đọc Bank User (Đọc 10 words từ vị trí word 0)
  curl "http://0.0.0.0:8090/read/user?words=10&word_pointer=0"
  ```
- **Response Mẫu**:
  ```json
  {
    "bank": "epc",
    "hex": "E2806995000050187987763A",
    "bytes": 12,
    "reader_status": "0x01"
  }
  ```

---

### 3️⃣ Ghi dữ liệu vào Memory Bank Gen2 của Thẻ (Write Memory)
- **Phương thức**: `POST`
- **URL**: `http://0.0.0.0:8090/write/{bank}` (hoặc `http://0.0.0.0:8090/api/write/{bank}`)
- **Tham số `{bank}`**: `epc` hoặc `user` (`tid` là Read-Only, không ghi được).
- **Body JSON**:
  - `hex_data` (bắt buộc): Chuỗi Hex data cần ghi (độ dài byte phải là số chẵn, 1 word = 2 bytes).
  - `word_pointer` (tùy chọn): Offset bắt đầu ghi (Mặc định: EPC=2, User=0).
  - `access_password` (tùy chọn): Mật khẩu 4 bytes hex (Mặc định: "00000000").
- **Lệnh `curl` mẫu**:
  ```bash
  # Ghi 12 bytes mã EPC mới vào Bank EPC
  curl -X POST http://0.0.0.0:8090/write/epc \
    -H "Content-Type: application/json" \
    -d '{
      "hex_data": "E2806995000050187987763A",
      "word_pointer": 2,
      "access_password": "00000000"
    }'

  # Ghi dữ liệu custom vào Bank User
  curl -X POST http://0.0.0.0:8090/write/user \
    -H "Content-Type: application/json" \
    -d '{
      "hex_data": "1234567890ABCDEF",
      "word_pointer": 0
    }'
  ```
- **Response Mẫu**:
  ```json
  {
    "bank": "epc",
    "written_hex": "E2806995000050187987763A",
    "bytes_written": 12,
    "words_written": 6,
    "word_pointer": 2,
    "reader_status": "0x01"
  }
  ```

---

### 3️⃣ Chuyển đổi Chế độ Làm việc (Set WorkMode)
- **Phương thức**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8090/mode/{mode}`
- **Tham số `{mode}`**: `answer` (đọc từng thẻ) hoặc `active` (sẵn sàng quét liên tục).
- **Lệnh `curl` mẫu**:
  ```bash
  # Chuyển sang ActiveMode
  curl http://0.0.0.0:8090/mode/active

  # Chuyển sang AnswerMode
  curl http://0.0.0.0:8090/mode/answer
  ```

---

### 4️⃣ Điều khiển Còi bíp Phần cứng (Set Buzzer)
- **Phương thức**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8090/buzzer/{state}`
- **Tham số `{state}`**: `on` (bật còi) hoặc `off` (tắt còi).
- **Lệnh `curl` mẫu**:
  ```bash
  # Bật còi
  curl http://0.0.0.0:8090/buzzer/on

  # Tắt còi
  curl http://0.0.0.0:8090/buzzer/off
  ```

---

### 5️⃣ Bắt đầu / Dừng Quét liên tục (Inventory Control)
- **Phương thức**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8090/inventory/{action}`
- **Tham số `{action}`**: `start` (bắt đầu phát sóng quét) hoặc `stop` (dừng quét).
- **Điều kiện**: Cần chuyển sang `ActiveMode` trước khi gọi `start`.
- **Lệnh `curl` mẫu**:
  ```bash
  # Bắt đầu quét liên tục
  curl http://0.0.0.0:8090/inventory/start

  # Dừng quét liên tục
  curl http://0.0.0.0:8090/inventory/stop
  ```

---

### 6️⃣ Cấu hình Chế độ Bộ lọc Thẻ (Filter Mode & Absence Timeout)
- **Phương thức**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8090/filter` (hoặc `http://0.0.0.0:8090/api/filter`)
- **Mô tả**:
  - `GET /filter`: Xem cấu hình lọc hiện tại.
  - `POST /filter`: Thay đổi chế độ bộ lọc thẻ:
    - `"raw"`: Tắt lọc, phát 100% sự kiện thẻ `0x45` đọc được từ reader.
    - `"duplicate"`: Lọc trùng nhấc thẻ (Presence/Absence tracking). Thẻ chỉ được phát lại khi nhấc ra khỏi anten quá `absence_timeout_ms` (mặc định `1500ms`).
- **Body JSON (`POST`)**:
  ```json
  {
    "mode": "duplicate",
    "absence_timeout_ms": 1500
  }
  ```
- **Lệnh `curl` mẫu**:
  ```bash
  # Lấy cấu hình lọc hiện tại
  curl http://0.0.0.0:8090/filter

  # Chuyển sang Mode 'duplicate' với thời gian nhấc thẻ 2000ms
  curl -X POST http://0.0.0.0:8090/filter \
    -H "Content-Type: application/json" \
    -d '{"mode": "duplicate", "absence_timeout_ms": 2000}'

  # Chuyển sang Mode 'raw' (Tắt lọc)
  curl -X POST http://0.0.0.0:8090/filter \
    -H "Content-Type: application/json" \
    -d '{"mode": "raw"}'
  ```

---

### 6️⃣ Điều chỉnh Công suất Anten RF Power (Set Power in dBm)
- **Phương thức**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8090/webmin/power/{dbm}`
- **Tham số `{dbm}`**: Số nguyên từ `0` đến `30` (dBm).
- **Lệnh `curl` mẫu**:
  ```bash
  # Đặt công suất 20 dBm
  curl http://0.0.0.0:8090/webmin/power/20

  # Đặt công suất 30 dBm (Tối đa)
  curl http://0.0.0.0:8090/webmin/power/30
  ```

---

### 7️⃣ Webmin Kết nối Phần cứng theo Whitelist ID (Whitelist Connect)
- **Phương thức**: `POST`
- **URL**: `http://0.0.0.0:8090/webmin/connect`
- **Body `JSON`**:
  ```json
  {
    "whitelist": [
      {
        "hex_id": "0600ff0901a101090315002600ff750895408102090415002600ff750895409102c0",
        "name": "SWUSB_HID Reader 1"
      }
    ]
  }
  ```
- **Lệnh `curl` mẫu**:
  ```bash
  curl -X POST http://0.0.0.0:8090/webmin/connect \
    -H "Content-Type: application/json" \
    -d '{
      "whitelist": [
        {
          "hex_id": "0600ff0901a101090315002600ff750895408102090415002600ff750895409102c0",
          "name": "Reader 1"
        }
      ]
    }'
  ```
- **Response Mẫu**:
  ```json
  {
    "status_code": 0,
    "status_name": "ok",
    "message": "Kết nối thành công đầu đọc RFID tại cổng /dev/hidraw1.",
    "connected_path": "/dev/hidraw1",
    "matched_id_hex": "0600FF0901A101090315002600FF750895408102090415002600FF750895409102C0",
    "connected": true
  }
  ```

---

### 8️⃣ Kết nối WebSocket Bắn Event Thẻ Real-time (WebSocket Tags Stream)
- **Protocol**: `WS`
- **URL**: `ws://0.0.0.0:8090/ws/tags`
- **Mô tả**: Lắng nghe dữ liệu EPC thẻ real-time khi đầu đọc ở trạng thái `inventory_running: true`.
- **Dữ liệu JSON mẫu nhận về**:
  ```json
  {
    "type": "tag",
    "at": "12:40:15",
    "epc": "E2806995000050187987763A",
    "antenna": 1,
    "rssi_raw": 35
  }
  ```
