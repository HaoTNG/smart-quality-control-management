# UHF RFID Hardware Integration Tool & Pure API Gateway

[![C Standard](https://img.shields.io/badge/C-C11-blue.svg)](https://en.wikipedia.org/wiki/C11_(C_standard_revision))
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-green.svg)](https://fastapi.tiangolo.com/)
[![Linux HIDRAW](https://img.shields.io/badge/Linux-hidraw-orange.svg)](https://www.kernel.org/doc/Documentation/hid/hidraw.txt)
[![Hardware](https://img.shields.io/badge/Hardware-1a86%3Ae010-red.svg)](#ph%E1%BA%A1m-vi-ph%E1%BA%A7n-c%E1%BB%A9ng-%C4%91%C3%A3-x%C3%A1c-minh)

Giải pháp tích hợp phần cứng đầu đọc **UHF RFID Linux (`1a86:e010` SWUSB_HID)** hoàn chỉnh hai tầng:
1. **Tầng phần cứng C (Native HAL Shared Library)**: Biên dịch ra `build/librfid_api.so`, quản lý kết nối trực tiếp thiết bị Linux `/dev/hidraw*`, mã hóa/giải mã khung truyền RFID Gen2, đảm bảo thread-safe và khử trùng lặp thẻ (De-duplication) theo thời gian đơn điệu (monotonic clock).
2. **Tầng cổng giao tiếp Python (Pure Hardware API Gateway)**: Ứng dụng FastAPI thuần API (Headless), không dính mã UI ứng dụng, cung cấp chuẩn hóa RESTful HTTP & WebSocket cho các đội ngũ Backend/Frontend dễ dàng gọi và tích hợp.

---

## 📋 Mục lục

1. [Phạm vi Phần cứng & Chức năng](#-ph%E1%BA%A1m-vi-ph%E1%BA%A7n-c%E1%BB%A9ng--ch%E1%BB%A9c-n%C4%83ng)
2. [Kiến trúc Hệ thống (System Architecture)](#-ki%E1%BA%BFn-tr%C3%BAc-h%E1%BB%87-th%E1%BB%91ng-system-architecture)
3. [Cấu trúc Thư mục Dự án](#-c%E1%BA%A5u-tr%C3%BAc-th%C6%B0-m%E1%BB%A5c-d%E1%BB%B1-%C3%A1n)
4. [Hướng dẫn Cài đặt & Khởi chạy Nhanh](#-h%C6%B0%E1%BB%9Bng-d%E1%BA%ABn-c%C3%A0i-%C4%91%E1%BA%B7t--kh%E1%BB%9Fi-ch%E1%BA%A1y-nhanh)
5. [Danh sách REST & WebSocket API Gateway](#-danh-s%C3%A1ch-rest--websocket-api-gateway)
6. [C ABI Native Driver (Lớp C Shared Library)](#-c-abi-native-driver-l%E1%BB%9Bp-c-shared-library)
7. [Tài liệu Chi tiết Liên quan](#-t%C3%A0i-li%E1%BB%87u-chi-ti%E1%BA%BFt-li%C3%AAn-quan)

---

## 🎯 Phạm vi Phần cứng & Chức năng

### Phần cứng hỗ trợ
* **USB Vendor ID / Product ID**: `1a86:e010` (`SWUSB_HID` UHF RFID Reader).
* **Linux Interface**: Kết nối qua USB Vendor HID Interface (`64-byte Report Descriptor`). Tự động lọc bỏ các interface giả lập bàn phím (Keyboard HID).

### Tính năng đã xác minh (Verified Features)
* 📖 **Đọc Memory Bank Gen2**: Đọc các ngân hàng bộ nhớ TID (Read-only), EPC, User (`Command 0x02`).
* ✍️ **Ghi Memory Bank Gen2**: Ghi dữ liệu Hex vào EPC Bank và User Bank (`Command 0x03`).
* ⚙️ **Cấu hình Tham số Phần cứng**: Chuyển đổi `WorkMode` (`AnswerMode` / `ActiveMode`), Cài đặt công suất phát anten `RF Power` (0..30 dBm), Bật/Tắt còi bíp (`Buzzer`) (`Command 0x21`).
* 🏷️ **Quét thẻ liên tục (Inventory)**: Bắt đầu/Dừng quét liên tục (`Command 0x01` / `0x40`) và nhận sự kiện real-time Active Mode Tag Event (`Command 0x45`).
* 🎛️ **Bộ lọc thẻ Tùy chỉnh (Configurable Tag Filter)**: Cung cấp 2 chế độ lọc thẻ linh hoạt ở tầng Python: Mode `raw` (Tắt lọc, bắn 100% event thô từ reader) và Mode `duplicate` (Lọc trùng thông minh theo cơ chế Nhấc thẻ ra/Presence & Absence State Machine).
* 📡 **WebSocket Stream**: Đẩy stream sự kiện EPC thẻ RFID real-time về client theo cổng `/ws/tags`.
* 🖥️ **Client Simulator Demo**: Trang mô phỏng Client gọi API độc lập tại `/demo`.

---

## 🏗️ Kiến trúc Hệ thống (System Architecture)

Dự án tuân thủ nghiêm ngặt mô hình phân tầng độc lập (Layered Architecture):

```mermaid
graph TD
    Client[Frontend / Backend Client App] -->|HTTP REST / WS| Gateway[FastAPI Hardware Gateway app/main.py]
    ClientDemo[Client Simulator Demo /demo] -->|HTTP REST / WS| Gateway
    
    subgraph Python Gateway Layer
        Gateway --> Router[API Router app/api/]
        Router --> Service[ReaderService Singleton app/core/service.py]
        Service --> Filters[Python Tag Filter Strategy app/core/filters.py]
        Service --> FFI[Ctypes FFI Bindings app/core/ffi_bindings.py]
    end
    
    subgraph C Native HAL Driver Layer
        FFI -->|C ABI Calls| CLib[build/librfid_api.so]
        CLib --> Transport[rfid_transport.c Linux hidraw I/O]
    end
    
    subgraph Linux Kernel & Hardware
        Transport -->|/dev/hidrawX| Reader[SWUSB_HID RFID Reader 1a86:e010]
        Reader -->|Gen2 Protocol| RFIDTag((RFID Tag))
    end
```

### Luồng xử lý chính:
1. **Python Gateway Layer**: Nhận HTTP JSON request từ Client, validate qua Pydantic schema, gọi hàm C tương ứng qua `ctypes`. Trong chế độ Active Mode, `stream_loop()` chuyển các sự kiện thẻ qua `app/core/filters.py` (chọn mode `raw` phát 100% hoặc `duplicate` lọc nhấc thẻ) trước khi phát về WebSocket.
2. **C Driver Layer**: Đảm nhận đóng gói khung tin (`SW` Request Frame), tính Checksum bù hai, đọc/ghi file descriptor Linux `/dev/hidraw*`, và phân tích khung tin nhận (`CT` Response Frame).

---

## 📁 Cấu trúc Thư mục Dự án

```text
.
├── app/                        # Tầng Python Pure Hardware API Gateway
│   ├── api/                    # Cấu trúc Router phân chia theo mô-đun API
│   │   ├── routes/             # Routes: status.py, controls.py, readwrite.py, webmin.py, websocket.py
│   │   └── router.py           # APIRouter tổng hợp toàn bộ mảng routes
│   ├── client_simulator/       # WebUI Client Simulator mô phỏng gọi API Gateway (/demo)
│   │   └── index.html
│   ├── core/                   # Mô-đun cốt lõi quản lý FFI, Filters và Service
│   │   ├── config.py           # Đọc đường dẫn thư viện build/librfid_api.so
│   │   ├── ffi_bindings.py     # Đăng ký Ctypes C-Structures và CDLL Function Signatures
│   │   ├── filters.py          # Strategy Pattern quản lý Bộ lọc thẻ (RawFilter vs DuplicatePresenceFilter)
│   │   └── service.py          # Singleton Service quản lý vòng đời connection C context & WebSocket stream
│   ├── schemas/                # Schemas dữ liệu Pydantic Request / Response Validation
│   │   ├── reader.py           # Schemas ReadBody, WriteBody, StatusResponse, FilterConfigSchema
│   │   └── webmin.py           # Schemas WebminConnectBody, WebminConnectResult
│   ├── main.py                 # Entrypoint chính khởi chạy API Gateway Server
│   ├── requirements.txt        # Các thư viện phụ thuộc Python (FastAPI, Uvicorn, Pydantic)
│   └── README.md               # Tài liệu chi tiết hướng dẫn gọi API cho Backend/Frontend Team
│
├── src/librfid_api/            # Tầng C Hardware Abstraction Layer (HAL Driver)
│   ├── librfid_api.h           # Header Public C ABI công khai cho Python/ctypes
│   ├── librfid_api.c           # Implement các hàm mở/đóng và khởi tạo C context
│   ├── librfid_webmin.h/.c     # Mô-đun quét & mở kết nối thiết bị theo Whitelist Hex ID
│   ├── reader_context.h        # C-Struct lưu trạng thái reader handle, POSIX mutex, power, mode
│   ├── rfid_filter.h/.c        # C-Level helper khử trùng EPC
│   ├── rfid_readwrite.h/.c     # Đọc/Ghi dữ liệu Memory Bank Gen2 (Command 0x02 & Command 0x03)
│   ├── rfid_stream_mode.h/.c   # Cấu hình WorkMode, Buzzer, Inventory & Nhận event 0x45
│   └── rfid_transport.h/.c    # Quản lý I/O /dev/hidraw, đóng gói HID Report & Checksum bù hai
│
├── build/                      # Thư mục lưu trữ artifact thư viện C
│   └── librfid_api.so          # Thư viện động C (.so) tạo ra bởi Makefile
│
├── virtual_device/             # Server Giả lập Thiết bị Ảo (Port 8091) không cần phần cứng
├── service/                    # Kịch bản đóng gói PyInstaller & Cài đặt Linux systemd service
├── action/                     # Ứng dụng KCS / Inspection mô phỏng tích hợp Odoo
├── Makefile                    # Kịch bản biên dịch C Shared Library (-std=c11, -fPIC, -pthread)
├── README.md                   # Tài liệu Tổng quan Dự án (File hiện tại)
└── FRAME_MAPPING.md            # Tài liệu Ánh xạ chi tiết 100% từng Byte Khung truyền RFID
```

---

## 🚀 Hướng dẫn Cài đặt & Khởi chạy Nhanh

### 1. Yêu cầu Hệ thống
* **Hệ điều hành**: Linux (Ubuntu, Debian, Raspbian, Fedora, Arch, Custom Linux Distro...).
* **Trình biên dịch C**: `gcc` hoặc `clang` hỗ trợ chuẩn C11.
* **Môi trường Python**: Python `3.10` trở lên.
* **Quyền truy cập phần cứng**: Quyền truy cập đọc/ghi các file `/dev/hidraw*` (chạy bằng `sudo` hoặc cấu hình Linux `udev rules`).

### 2. Các bước Khởi chạy

```bash
# Bước 1: Truy cập thư mục dự án
cd /home/pd/T4Tek/demo_UHF/output

# Bước 2: Tạo và kích hoạt môi trường ảo Python (Virtual Environment)
python3 -m venv .venv
source .venv/bin/activate

# Bước 3: Cài đặt các thư viện Python phụ thuộc
pip install -r app/requirements.txt

# Bước 4: Biên dịch thư viện C Shared Library (librfid_api.so)
make

# Bước 5: Khởi chạy API Gateway Server (yêu cầu sudo để đọc /dev/hidraw*)
sudo .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090
```

### 3. Kiểm tra Trạng thái Runtime
Sau khi khởi chạy thành công, mở trình duyệt truy cập:
* 📊 **Swagger OpenAPI Auto-Docs**: [http://0.0.0.0:8090/docs](http://0.0.0.0:8090/docs)
* 🖥️ **Client Simulator Demo**: [http://0.0.0.0:8090/demo](http://0.0.0.0:8090/demo)
* 📌 **Kiểm tra Healthcheck API**: [http://0.0.0.0:8090/status](http://0.0.0.0:8090/status)

---

## 📡 Danh sách REST & WebSocket API Gateway

Tất cả các API được thiết kế ngắn gọn, tường minh và nhất quán để ứng dụng Client gọi dễ dàng:

| Phương thức | Endpoint | Thẻ Tag OpenAPI | Mô tả Chức năng |
| :---: | :--- | :--- | :--- |
| `GET` | `/status` | **Status** | Lấy trạng thái kết nối, WorkMode, trạng thái quét, còi bíp và dBm Power. |
| `GET` / `POST` | `/read/{bank}` | **Memory Read/Write** | Đọc dữ liệu Memory Bank Gen2 (`epc`, `tid`, `user`). Hỗ trợ GET URL hoặc POST. |
| `POST` | `/write/{bank}` | **Memory Read/Write** | Ghi chuỗi Hex Data mới vào Memory Bank Gen2 (`epc`, `user`). |
| `GET` / `POST` | `/mode/{mode}` | **Controls** | Chuyển đổi chế độ hoạt động (`answer` hoặc `active`). |
| `GET` / `POST` | `/buzzer/{state}` | **Controls** | Bật hoặc Tắt còi bíp phần cứng (`on` hoặc `off`). |
| `GET` / `POST` | `/inventory/{action}` | **Controls** | Bắt đầu (`start`) hoặc Dừng (`stop`) quét liên tục. |
| `GET` / `POST` | `/scan` | **Controls** | Quét 1 lần (one-shot) và trả về cả EPC và TID của thẻ RFID trong cùng 1 response. |
| `GET` / `POST` | `/filter` | **Controls** | Lấy/Thay đổi cấu hình bộ lọc thẻ (`raw` hoặc `duplicate` kèm `absence_timeout_ms`). |
| `POST` | `/webmin/connect` | **Webmin Admin** | Mở kết nối phần cứng quét chọn theo danh sách Whitelist Hex ID. |
| `GET` / `POST` | `/webmin/power/{dbm}` | **Webmin Admin** | Cấu hình công suất phát Anten RF (`0` .. `30` dBm). |
| `WS` | `/ws/tags` | **WebSocket** | Websocket Stream bắn event EPC thẻ RFID real-time về Client. |

> 💡 *Chi tiết tham số Body JSON và ví dụ lệnh `curl` mẫu cho từng API xem tại: [app/README.md](file:///home/pd/T4Tek/demo_UHF/output/app/README.md).*

---

## ⚙️ C ABI Native Driver (Lớp C Shared Library)

Thư viện C native cung cấp ABI sạch ([src/librfid_api/librfid_api.h](file:///home/pd/T4Tek/demo_UHF/output/src/librfid_api/librfid_api.h)) không chứa bất kỳ mã Python hay HTTP nào:

```c
/* Vòng đời mở / đóng kết nối thiết bị */
int librfid_api_open(struct librfid_api_reader **reader);
void librfid_api_close(struct librfid_api_reader *reader);

/* Cấu hình phần cứng (Command 0x21) */
int librfid_api_set_work_mode(struct librfid_api_reader *reader, uint8_t mode, int timeout_ms);
int librfid_api_set_buzzer(struct librfid_api_reader *reader, bool enabled, int timeout_ms);
int librfid_api_set_power(struct librfid_api_reader *reader, uint8_t power_dbm, int timeout_ms);
int librfid_api_set_debounce(struct librfid_api_reader *reader, uint32_t debounce_ms);

/* Điều khiển quét & Nhận Event (Command 0x01, 0x40, 0x45) */
int librfid_api_start_inventory(struct librfid_api_reader *reader, int timeout_ms);
int librfid_api_stop_inventory(struct librfid_api_reader *reader, int timeout_ms);
int librfid_api_next_tag_event(struct librfid_api_reader *reader, struct librfid_api_tag_event *event, int timeout_ms);

/* Đọc / Ghi Memory Bank Gen2 (Command 0x02 & Command 0x03) */
int librfid_api_read(struct librfid_api_reader *reader, const struct librfid_api_read_request *req, struct librfid_api_read_response *res, int timeout_ms);
int librfid_api_write(struct librfid_api_reader *reader, const struct librfid_api_write_request *req, struct librfid_api_write_response *res, int timeout_ms);
```

### Lệnh biên dịch C riêng biệt (Standalone C Build)
```bash
make clean && make
```

---

## 📖 Tài liệu Chi tiết Liên quan

* 📑 **[docs/API_SCAN.md](file:///home/pd/T4Tek/demo_UHF/output/docs/API_SCAN.md)**: Hướng dẫn gọi API Quét Thẻ One-Shot (`/scan`) trả về cả EPC và TID trong cùng 1 response.
* 📘 **[app/README.md](file:///home/pd/T4Tek/demo_UHF/output/app/README.md)**: Hướng dẫn gọi API, định dạng dữ liệu JSON request/response và ví dụ lệnh `curl`.
* 📙 **[FRAME_MAPPING.md](file:///home/pd/T4Tek/demo_UHF/output/FRAME_MAPPING.md)**: Tài liệu đối chiếu từng Byte khung truyền USB HID (`SW` Request / `CT` Response Frame), công thức tính Checksum bù hai và log khảo sát thô từ ReaderSoft Windows.
