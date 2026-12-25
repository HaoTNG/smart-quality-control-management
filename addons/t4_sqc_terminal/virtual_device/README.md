# Virtual Hardware Device Simulator (`/virtual_device`)

Mô-đun giả lập phần cứng đầu đọc UHF RFID Reader độc lập dành cho lập trình viên (Dev Test Mode).

> 📌 **Lưu ý Quan trọng**: 
> Mô-đun này hoàn toàn **tách biệt khỏi mã nguồn ứng dụng thật** (`app/`, `src/`, `build/`). 
> **KHÔNG YÊU CẦU phần cứng thật**, **KHÔNG YÊU CẦU file C shared library** (`librfid_api.so`), và **KHÔNG YÊU CẦU quyền `sudo`**.

---

## 🚀 1. Hướng dẫn Khởi chạy Server Giả lập

Mở terminal tại thư mục gốc dự án và chạy kịch bản Uvicorn với port tùy chọn (ví dụ: `8091` để không trùng với server thật `8090`):

```bash
cd /home/pd/T4Tek/demo_UHF/output
.venv/bin/uvicorn virtual_device.main:app --host 0.0.0.0 --port 8091
```

Sau khi chạy, ứng dụng giả lập sẽ lập tức lắng nghe tại `http://0.0.0.0:8091`.

---

## 🔗 2. Các Đường dẫn Truy cập Nhanh

* 📊 **Swagger OpenAPI Auto-Docs**: [http://0.0.0.0:8091/docs](http://0.0.0.0:8091/docs)
* 🖥️ **Client Simulator Demo (Virtual Mode)**: [http://0.0.0.0:8091/demo](http://0.0.0.0:8091/demo)
* 📌 **Kiểm tra trạng thái đầu đọc ảo**: [http://0.0.0.0:8091/status](http://0.0.0.0:8091/status)

---

## 📡 3. Danh sách Chi tiết Tất cả API Giả lập & Lệnh `curl` Mẫu

### 1️⃣ Lấy Trạng thái Thiết bị Ảo
- **Method**: `GET`
- **URL**: `http://0.0.0.0:8091/status`
- **Lệnh `curl`**:
  ```bash
  curl http://127.0.0.1:8091/status
  ```
- **Response Mẫu**:
  ```json
  {
    "connected": true,
    "mode": "answer",
    "inventory_running": false,
    "buzzer": false,
    "power_dbm": 15,
    "device_path": "/dev/hidraw_virtual0"
  }
  ```

---

### 2️⃣ Đọc Memory Bank Thẻ Ảo
- **Method**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8091/read/{bank}` (`epc`, `tid`, `user`)
- **Lệnh `curl` mẫu**:
  ```bash
  # Đọc Bank EPC
  curl http://127.0.0.1:8091/read/epc

  # Đọc Bank TID
  curl http://127.0.0.1:8091/read/tid
  ```
- **Response Mẫu**:
  ```json
  {
    "bank": "epc",
    "hex": "E280689400005028A01228BB",
    "bytes": 12,
    "reader_status": "0x01",
    "mock": true
  }
  ```

---

### 3️⃣ Ghi Dữ liệu vào Memory Bank Thẻ Ảo
- **Method**: `POST`
- **URL**: `http://0.0.0.0:8091/write/{bank}` (`epc`, `user`)
- **Lệnh `curl` mẫu**:
  ```bash
  curl -X POST http://127.0.0.1:8091/write/epc \
    -H "Content-Type: application/json" \
    -d '{
      "hex_data": "112233445566778899001122",
      "word_pointer": 2,
      "access_password": "00000000"
    }'
  ```
- **Response Mẫu**:
  ```json
  {
    "bank": "epc",
    "written_hex": "112233445566778899001122",
    "bytes_written": 12,
    "words_written": 6,
    "word_pointer": 2,
    "reader_status": "0x01",
    "mock": true
  }
  ```

---

### 4️⃣ Chuyển đổi WorkMode Ảo
- **Method**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8091/mode/{mode}` (`answer` hoặc `active`)
- **Lệnh `curl` mẫu**:
  ```bash
  curl http://127.0.0.1:8091/mode/active
  ```

---

### 5️⃣ Điều khiển Bật/Tắt Còi Bíp Ảo
- **Method**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8091/buzzer/{state}` (`on` hoặc `off`)
- **Lệnh `curl` mẫu**:
  ```bash
  curl http://127.0.0.1:8091/buzzer/on
  ```

---

### 6️⃣ Kích hoạt / Dừng Quét Liên tục Ảo
- **Method**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8091/inventory/{action}` (`start` hoặc `stop`)
- **Lệnh `curl` mẫu**:
  ```bash
  curl http://127.0.0.1:8091/inventory/start
  ```

---

### 7️⃣ Cấu hình Chế độ Lọc Thẻ Ảo (Filter Mode)
- **Method**: `GET` hoặc `POST`
- **URL**: `http://0.0.0.0:8091/filter`
- **Lệnh `curl` mẫu**:
  ```bash
  curl -X POST http://127.0.0.1:8091/filter \
    -H "Content-Type: application/json" \
    -d '{"mode": "duplicate", "absence_timeout_ms": 2000}'
  ```

---

### 7️⃣ Webmin Admin Giả lập
- **Method**: `POST`
- **URL**: `http://0.0.0.0:8091/webmin/connect`
- **Lệnh `curl` mẫu**:
  ```bash
  curl -X POST http://127.0.0.1:8091/webmin/connect \
    -H "Content-Type: application/json" \
    -d '{
      "whitelist": [
        {
          "hex_id": "0600ff0901a101090315002600ff750895408102090415002600ff750895409102c0",
          "name": "Virtual Reader 1"
        }
      ]
    }'
  ```

---

### 8️⃣ WebSocket Tag Stream Ảo Real-time
- **Protocol**: `WS`
- **URL**: `ws://0.0.0.0:8091/ws/tags`
- **Mô tả**: Lắng nghe dữ liệu EPC giả lập phát sinh liên tục tự động mỗi 300ms khi `inventory_running: true`.
- **Event Mẫu**:
  ```json
  {
    "type": "tag",
    "at": "15:08:30",
    "epc": "E280689400005028A01228BB",
    "antenna": 1,
    "rssi_raw": 34,
    "device_path": "/dev/hidraw_virtual0"
  }
  ```
