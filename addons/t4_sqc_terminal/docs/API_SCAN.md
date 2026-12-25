# API Quét Thẻ RFID One-Shot (`/scan`)

Tài liệu này mô tả chi tiết API `/scan` phục vụ việc quét đồng thời **EPC và TID** của thẻ UHF RFID trong 1 request duy nhất (one-shot read) dành cho hệ thống KCS và tích hợp ứng dụng đối tác.

---

## 📌 Endpoint Info

- **URL**: `/scan` hoặc `/api/scan`
- **Method**: `POST` (hỗ trợ cả `GET`)
- **Query Parameters**:
  - `timeout_ms` (integer, mặc định `8000` ms, phạm vi đề xuất 1000 - 30000 ms): Thời gian chờ tối đa để đọc thẻ RFID.

---

## 📥 Request Example

### HTTP POST
```http
POST /scan?timeout_ms=8000 HTTP/1.1
Host: 127.0.0.1:8090
Content-Type: application/json
```

### cURL
```bash
curl -X POST "http://127.0.0.1:8090/scan?timeout_ms=8000"
```

---

## 📤 Response Specifications

### 1. Thành công (HTTP 200 OK)

Trả về dữ liệu dạng JSON chứa thông tin thẻ RFID đọc được:

```json
{
  "ok": true,
  "epc": "E280689400005028A01228BB",
  "tid": "E28011052000010203040506",
  "antenna": 1,
  "rssi_raw": 38,
  "at": "2026-10-07T08:50:00.123456+00:00"
}
```

#### Chi tiết các trường:
| Trường | Kiểu dữ liệu | Mô tả |
| :--- | :--- | :--- |
| `ok` | `boolean` | `true` xác nhận thao tác thành công. |
| `epc` | `string` | Mã EPC dạng chuỗi Hex, viết in hoa, không khoảng trắng hay tiền tố `0x`. |
| `tid` | `string` | Mã định danh phần cứng Memory Bank TID (Read-Only) dạng Hex in hoa. |
| `antenna` | `integer` | ID anten bắt được tín hiệu thẻ (ví dụ `1`, `2`). |
| `rssi_raw` | `integer` | Cường độ tín hiệu thẻ đọc được (giá trị raw). |
| `at` | `string` | Thời điểm hoàn tất đọc thẻ dạng ISO-8601 UTC. |

---

### 2. Xử lý Lỗi (Error Handling)

API trả về lỗi với mã HTTP tiêu chuẩn kèm trường `"detail"` hiển thị thông báo bằng tiếng Việt:

#### 🔴 HTTP 408 Request Timeout (Hết thời gian chờ)
Xảy ra khi trong khoảng `timeout_ms` không có bất kỳ thẻ RFID nào xuất hiện trong vùng đọc.

```json
{
  "detail": "Không phát hiện RFID trong thời gian chờ."
}
```

#### 🔴 HTTP 503 Service Unavailable (Lỗi kết nối phần cứng)
Xảy ra khi không thể kết nối tới phần cứng đầu đọc RFID hoặc mất kết nối thiết bị.

```json
{
  "detail": "Không kết nối được đầu đọc RFID phần cứng."
}
```

---

## ⚡ Hành vi kỹ thuật của API

1. **Chế độ One-shot**: Nhận 1 thẻ và trả về kết quả ngay lập tức, không để quá trình quét chạy ngầm (`inventory_running = false`).
2. **Đa thẻ (Multi-tag)**: Khi xuất hiện nhiều thẻ trong vùng đọc, hệ thống tự động lọc và chọn thẻ có cường độ tín hiệu **RSSI mạnh nhất**.
3. **Đồng nhất EPC & TID**: Đảm bảo `epc` và `tid` trong duy nhất 1 response luôn thuộc về cùng 1 chip RFID.
4. **Hỗ trợ Virtual Device**: Endpoint `/scan` cũng được hỗ trợ tương tự trên cổng `8091` của Virtual Device (Simulator).
