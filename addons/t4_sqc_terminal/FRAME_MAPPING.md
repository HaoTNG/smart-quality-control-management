# UHF RFID SWUSB_HID Protocol Frame Mapping

Tài liệu hướng dẫn ánh xạ (Mapping) chi tiết 100% từng byte cho khung truyền nhận dữ liệu qua cổng Linux `/dev/hidraw*` của đầu đọc UHF RFID (`1a86:e010`).

---

## 1. Tổng quan Kiến trúc Khung truyền (Frame Architecture)

Mọi quá trình giao tiếp dữ liệu qua Linux `hidraw` gồm 2 tầng lớp byte:

```text
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ Tầng 1: Linux USB HID Report Buffer (Cố định tròn 65 Bytes cho write())                 │
│ ┌──────┬────────────┬─────────────────────────────────────────────────┬───────────────┐ │
│ │ r[0] │    r[1]    │ r[2] .................................. r[n+15] │ r[n+16..64]   │ │
│ │ 0x00 │ LEN_FRAME  │ SW Frame Payload (Header, Cmd, Payload, CS)     │ Zero Padding  │ │
│ └──────┴────────────┴─────────────────────────────────────────────────┴───────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Tầng USB HID Report (Tầng vỏ)**: Cố định đúng **65 Bytes** khi gọi `write(fd, buffer, 65)`.
2. **Tầng Giao thức RFID (Frame SW - Tầng ruột)**: Đóng gói từ `r[2]` trở đi, bắt đầu bằng `'S'` `'W'`.

---

## 2. Chi tiết Ánh xạ Byte Khung Gửi (Request Frame `SW`)

Ví dụ thực tế cho **Lệnh Đọc Thẻ Gen2 Read (`cmd = 0x02`)**:
* Đọc **Bank 1 (EPC)**, từ **Word pointer = 2**, lấy **6 Words (12 bytes)**, Mật khẩu `00 00 00 00`.
* Tham số: Độ dài Payload `n = 7` bytes, Độ dài LEN = `10` bytes (`0x000A`), Tổng khung SW = `14` bytes (`0x0E`).

| STT Byte | Index mảng `r[65]` | Giá trị Hex | Tên Byte | Tầng Lớp | Ý nghĩa & Vai trò chi tiết |
| :---: | :---: | :---: | :--- | :---: | :--- |
| **1** | **`r[0]`** | `0x00` | **Report ID** | USB HID | **HID Output Report ID**. Tròn `0x00` cho Linux `hidraw`. |
| **2** | **`r[1]`** | `0x0E` | **Frame Length** | USB HID | Độ dài thực của khung `SW` bên trong (`14` bytes = `0x0E`). |
| **3** | **`r[2]`** | **`0x53`** | **Header 'S'** | **Khung SW** | ASCII `'S'` (Start of Write) - Đánh dấu bắt đầu gói tin gửi. |
| **4** | **`r[3]`** | **`0x57`** | **Header 'W'** | **Khung SW** | ASCII `'W'` (Write Frame) - Xác định gói tin gửi Host -> Reader. |
| **5** | **`r[4]`** | **`0x00`** | **LEN_H** | **Khung SW** | Byte cao của độ dài LEN (Big-Endian). |
| **6** | **`r[5]`** | **`0x0A`** | **LEN_L** | **Khung SW** | Byte thấp của độ dài LEN (`10` bytes = `0x0A`, tính từ Address đến Checksum). |
| **7** | **`r[6]`** | **`0xFF`** | **Address** | **Khung SW** | Địa chỉ đầu đọc (`0xFF` = Broadcast gửi cho tất cả reader). |
| **8** | **`r[7]`** | **`0x02`** | **Command** | **Khung SW** | **Mã lệnh thực thi** (`0x02` = Gen2 Direct Read Memory). |
| **9** | **`r[8]`** | **`0x01`** | **Payload[0]** | **7-byte Payload** | **Bank**: Chọn Bank 1 (EPC Memory). |
| **10** | **`r[9]`** | **`0x02`** | **Payload[1]** | **7-byte Payload** | **Word Pointer**: Đọc từ vị trí Word số 2. |
| **11** | **`r[10]`** | **`0x06`** | **Payload[2]** | **7-byte Payload** | **Words**: Đọc tổng cộng 6 Words (12 bytes). |
| **12** | **`r[11]`** | **`0x00`** | **Payload[3]** | **7-byte Payload** | **Access Password Byte 1** (`0x00`). |
| **13** | **`r[12]`** | **`0x00`** | **Payload[4]** | **7-byte Payload** | **Access Password Byte 2** (`0x00`). |
| **14** | **`r[13]`** | **`0x00`** | **Payload[5]** | **7-byte Payload** | **Access Password Byte 3** (`0x00`). |
| **15** | **`r[14]`** | **`0x00`** | **Payload[6]** | **7-byte Payload** | **Access Password Byte 4** (`0x00`). |
| **16** | **`r[15]`** | **`0x91`** | **Checksum** | **Khung SW** | **Byte kiểm lỗi bù hai**. Tính bằng `(-sum(r[2..14])) & 0xFF`. |
| **17..65**| **`r[16..64]`**| `0x00...` | **Zero Padding** | USB HID | **49 bytes số 0 đệm**. Đảm bảo đúng độ dài 65 bytes khi `write()`. |

---

## 3. Chi tiết Ánh xạ Byte Khung Nhận (Response Frame `CT`)

Khi gọi `read(fd, buffer, 64)`, reader trả về tối đa **64 Bytes**.

Ví dụ cho phản hồi thành công của **Lệnh Đọc Thẻ Gen2 Read (`cmd = 0x02`)**:

| Offset | Giá trị Hex | Tên Byte | Ý nghĩa Chi tiết |
| :---: | :---: | :--- | :--- |
| **`x[0]`** | `0x43` | **Header 'C'** | ASCII `'C'` (Confirm / Output Response). |
| **`x[1]`** | `0x54` | **Header 'T'** | ASCII `'T'` (Tag Response frame). |
| **`x[2]`** | `0x00` | **LEN_H** | Byte cao của độ dài LEN (Big-Endian). |
| **`x[3]`** | `0x10` | **LEN_L** | Byte thấp của độ dài LEN (`16` bytes = `0x10`). |
| **`x[4]`** | `0xFF` / `0x00` | **Address** | Địa chỉ phản hồi của reader. |
| **`x[5]`** | `0x02` | **Command** | Mã lệnh khớp với lệnh gửi đi (`0x02`). |
| **`x[6]`** | `0x01` | **Status** | **Trạng thái thực thi**: `0x01` = Thành công. |
| **`x[7..18]`** | `XX XX ...` | **Data Bytes** | **12 bytes dữ liệu hex** đọc ra từ thẻ RFID Gen2. |
| **`x[19]`** | `CS` | **Checksum** | Byte kiểm lỗi bù hai của khung CT. |

---

## 4. Bảng Tra cứu Mã lệnh (Command Lookup Table)

| Command Code | Payload Gửi | Status Thành công | Chức năng & Vai trò |
| :---: | :--- | :---: | :--- |
| **`0x21`** | 18 bytes (`params[]`) | `0x01` | Cấu hình WorkMode (Answer/Active), Công suất dBm và Bật/Tắt Còi. |
| **`0x01`** | 3 bytes `0x00 0x00 0x00` | `0x00` | **Start Inventory**: Khởi động phát sóng quét liên tục. |
| **`0x40`** | Rỗng (0 bytes) | `0x00` | **Stop Inventory**: Dừng quét liên tục. |
| **`0x02`** | 7 bytes (`bank, ptr, words, pass[4]`) | `0x01` | **Gen2 Direct Read**: Đọc 1 lần dữ liệu từ Memory Bank. |
| **`0x03`** | 7 + N bytes (`bank, ptr, words, pass[4], data[N]`) | `0x01` | **Gen2 Direct Write**: Ghi dữ liệu vào Memory Bank (EPC, User, Reserved). |
| **`0x45`** | Reader tự phát về | `0x01` | **Active Tag Event**: Sự kiện real-time chứa EPC, Antenna, RSSI. |

---

### 4.1. Chi tiết Ánh xạ Payload 18 Bytes cho Lệnh Cấu hình `0x21` (WorkMode, Buzzer & Anten dBm)

Lệnh **`0x21`** (Set Parameters) chịu trách nhiệm ghi toàn bộ 18 bytes tham số phần cứng xuống đầu đọc. 

Khung gửi tin tổng thể qua USB HID:
```text
53 57 | 00 15 | FF | 21 | D3 55 00 MM 00 00 PP BB 00 31 80 00 00 00 0A 01 00 | CS
                            └──────────────────── 18 Bytes Payload ──────────────────┘
```

#### Bảng ánh xạ 18 Bytes Payload của Lệnh `0x21`:

| Payload Index | Offset Byte | Tên Tham số | Ý nghĩa & Giá trị Hex Quy đổi |
| :---: | :---: | :--- | :--- |
| **`p[0..1]`** | `0..1` | Header tham số | Cố định `D3 55` |
| **`p[2]`** | `2` | Dự phòng | `0x00` |
| **`p[3]`** | `3` | **WorkMode** | `0x00` = AnswerMode (Đọc memory 1 lần)<br>`0x01` = ActiveMode (Quét EPC liên tục) |
| **`p[4..5]`** | `4..5` | Dự phòng | `0x00 0x00` |
| **`p[6]`** | `6` | **RF Power Output (dBm)** | **`0x00` .. `0x1E` (Tương ứng 0 dBm .. 30 dBm)**<br>• `0x00` = 0 dBm<br>• `0x01` = 1 dBm<br>• `0x0F` = 15 dBm (Mặc định)<br>• `0x10` = 16 dBm<br>• `0x11` = 17 dBm<br>• `0x1E` = 30 dBm |
| **`p[7]`** | `7` | **Buzzer** | `0x00` = Tắt còi<br>`0x01` = Bật còi |
| **`p[8..17]`** | `8..17` | Tham số phụ (Tần số, Tari,...) | Cố định: `00 31 80 00 00 00 0A 01 00` |

#### Nhật ký Log mẫu Khảo sát từ Windows (Captured Raw Logs):
```text
# 1. Đọc tham số hiện tại (Command 0x20):
Send:    53 57 00 03 FF 20 34 
Receive: 43 54 00 15 00 20 01 D3 55 00 00 00 00 0F 00 00 31 80 00 00 00 0A 01 00 40
                                                ^^ (Công suất mặc định 0x0F = 15 dBm)

# 2. Đặt công suất 0 dBm (Byte 6 = 0x00):
Send:    53 57 00 15 FF 21 D3 55 00 00 00 00 00 00 00 31 80 00 00 00 0A 01 00 00 3D 

# 3. Đặt công suất 1 dBm (Byte 6 = 0x01):
Send:    53 57 00 15 FF 21 D3 55 00 00 00 00 01 00 00 31 80 00 00 00 0A 01 00 00 3C 

# 4. Đặt công suất 15 dBm (Byte 6 = 0x0F):
Send:    53 57 00 15 FF 21 D3 55 00 00 00 00 0F 00 00 31 80 00 00 00 0A 01 00 00 2E 

# 5. Đặt công suất 17 dBm (Byte 6 = 0x11):
Send:    53 57 00 15 FF 21 D3 55 00 00 00 00 11 00 00 31 80 00 00 00 0A 01 00 00 2C 
```

#### Quy tắc Bảo toàn Trạng thái (State Preservation):
Do Lệnh `0x21` ghi đè đồng thời **cả 18 bytes**, khi thay đổi bất kỳ thuộc tính nào (WorkMode, Buzzer, hoặc dBm Power), code C bắt buộc phải bảo toàn 2 thuộc tính còn lại:
```c
p[3] = reader->work_mode;       // Bảo toàn WorkMode (0x00 hoặc 0x01)
p[6] = reader->power_dbm;        // Bảo toàn RF Power (0x00..0x1E)
p[7] = reader->buzzer_enabled;  // Bảo toàn Buzzer (0x00 hoặc 0x01)
```

---

### 4.2. Ánh xạ Payload Lệnh Ghi Memory Bank (`0x03` Write Gen2 Memory)

Lệnh **`0x03`** là mã lệnh ghi Gen2 chung cho tất cả các Memory Bank (Bank 1: EPC, Bank 3: User, Bank 0: Reserved).

**Cấu trúc Payload gửi đi (7 + N bytes)**:
- `p[0]`: Memory Bank (`0x01` = EPC, `0x03` = User).
- `p[1]`: Word Pointer (Bắt đầu ghi từ offset word nào, ví dụ EPC ptr=2, User ptr=0).
- `p[2]`: Word Count `N_words` (Số words ghi, 1..24 words).
- `p[3..6]`: Access Password 4 bytes (Default: `0x00 0x00 0x00 0x00`).
- `p[7 .. 7 + 2*N_words - 1]`: Dữ liệu byte thực tế nạp vào thẻ (`data_length = 2 * N_words`).

**Log thực tế đã đối chiếu từ ReaderSoft Windows**:
```text
Send:    53 57 00 16 FF 03 01 02 06 00 00 00 00 AA BB 00 11 22 33 44 55 66 77 88 99 D3
         │  │  │  │  │  │  │  │  │  └───────┘ └─────────────────────────┘ │
         │  │  │  │  │  │  │  │  │  AccessPass  Data (12 Bytes Hex)       Checksum
         │  │  │  │  │  │  │  │  Words=6
         │  │  │  │  │  │  │  WordPointer=2
         │  │  │  │  │  │  Bank=1 (EPC)
         │  │  │  │  │  Cmd=0x03 (Write Gen2 Memory)
         │  │  │  │  Addr=FF
         │  │  LEN=0x0016 (22 bytes)
         Header 'SW'

Receive: 43 54 00 04 00 03 01 61
         │  │  │  │  │  │  │  └ Checksum
         │  │  │  │  │  │  └ Status 0x01 (Ghi thành công!)
         │  │  │  │  │  └ Cmd 0x03
         │  │  │  │  └ Addr 00
         │  │  LEN=0x0004
         Header 'CT'
```

---

## 5. Ánh xạ Byte Sự kiện Quét thẻ Real-time (`0x45` Event)

Khung dữ liệu `0x45` do reader tự động phát về khi có thẻ đi vào vùng ăng-ten:

```text
Offset  0  1  2  3  4  5  6  7...........13  14  15  16  17  18............(18+epc-1)  (15+l)
Data   43 54 00 1C 00 45 01 [ Reader Serial ]  01  0F  01  01  [   EPC Data Bytes   ]   RSSI  CS
                            └────── 7B ──────┘ Count Len Type Ant                      raw
```

* **`f[6]`**: Status (`0x01` là sự kiện hợp lệ).
* **`f[7..13]`**: Serial 7 byte định danh reader.
* **`f[14]`**: Số lượng thẻ thu được trong record (`0x01`).
* **`f[15]`** (`l`): Độ dài Record (`0x0F` = 15 bytes).
* **`f[16]`**: Loại thẻ (`0x01`).
* **`f[17]`**: Ăng-ten phát hiện thẻ (`0x01`).
* **`f[18 .. 18+epc-1]`**: Chuỗi byte mã EPC (`epc_length = l - 3 = 12 bytes`).
* **`f[15+l]`**: Cường độ tín hiệu RSSI thô.

---

## 6. Công thức Toán học Checksum Bù Hai

Checksum được tính trên tất cả các byte của khung (từ byte Header thứ 1 đến byte liền trước Checksum):

$$Checksum = (- \sum_{i=0}^{N-1} Byte_i) \pmod{256}$$

**Thuật toán trong C (`rfid_transport.c`)**:
```c
static uint8_t ck(const uint8_t* p, size_t n) {
    unsigned s = 0;
    while (n--) s += *p++;
    return (uint8_t)-s;
}
```

**Tính chất kiểm tra tính đúng đắn**:
$$(\sum \text{tất cả các byte bao gồm cả Checksum}) \pmod{256} == 0$$
