/*
 * Stable C ABI for a Python web API that controls one SWUSB_HID UHF reader.
 * This header deliberately contains no HTTP or database concepts.
 */
#ifndef LIBRFID_API_H
#define LIBRFID_API_H

#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define LIBRFID_API_VENDOR_ID  0x1a86
#define LIBRFID_API_PRODUCT_ID 0xe010
#define LIBRFID_API_MAX_DATA   54 /* Largest even data area that fits one HID reply. */
#define LIBRFID_API_MAX_EPC    48

enum librfid_api_status {               // MÃ LỖI
    LIBRFID_API_OK = 0,                 // Đọc thành công
    LIBRFID_API_INVALID_ARGUMENT = 1,   // Tham số đầu vào không hợp lệ
    LIBRFID_API_READER_NOT_FOUND = 2,   // Không tìm thấy LIBRFID_API_VENDOR_ID
    LIBRFID_API_READER_OPEN_FAILED = 3, // Tìm thấy thiết bị nhưng không mở được file /dev/hidrawX (thường do thiếu quyền sudo hoặc file lock).
    LIBRFID_API_TRANSPORT_FAILED = 4,   // Lỗi I/O truyền nhận USB HID (read/write thất bại).
    LIBRFID_API_TIMEOUT = 5,            // TimeOut
    LIBRFID_API_INVALID_REPLY = 6,      // Khung phản hồi CT bị sai header hoặc sai Checksum.
    LIBRFID_API_TAG_ERROR = 7,          // Lỗi từ phía thẻ RFID (ví dụ: thẻ không phản hồi hoặc sai mật khẩu access password).
    LIBRFID_API_BUFFER_TOO_SMALL = 8    // Buffer bộ nhớ truyền vào quá nhỏ.
};

enum librfid_api_bank {
    LIBRFID_API_BANK_RESERVED = 0,      // Chứa Kill Password & Access Password
    LIBRFID_API_BANK_EPC = 1,           // Chứa CRC, PC word và EPC ID
    LIBRFID_API_BANK_TID = 2,           // Mã định danh duy nhất của chip thẻ
    LIBRFID_API_BANK_USER = 3           // Vùng nhớ mở rộng cho ứng dụng ghi dữ liệu custom
};

enum librfid_api_work_mode {            // Lưu chế độ làm việc hiện tại (0: AnswerMode, 1: ActiveMode).
    LIBRFID_API_MODE_ANSWER = 0,
    LIBRFID_API_MODE_ACTIVE = 1
};

struct librfid_api_reader;

struct librfid_api_read_request {
    uint8_t bank;                       // Ngân hàng bộ nhớ (0-3)
    uint8_t word_pointer;               // Vị trí bắt đầu đọc (tính theo Word = 2 bytes)
    uint8_t words;                      // Số lượng Word cần đọc (1..27)
    uint8_t access_password[4];         // Mật khẩu truy cập 4 byte (mặc định 0x00 0x00 0x00 0x00)
};

struct librfid_api_read_response {
    uint8_t reader_status;              // Status byte trực tiếp từ reader
    uint8_t data[LIBRFID_API_MAX_DATA]; // Mảng byte dữ liệu đọc được
    size_t data_length;                 // Số byte thực tế đọc được
    char device_path[64];               // Thiết bị đã phản hồi
};

struct librfid_api_write_request {
    uint8_t bank;                       // Ngân hàng bộ nhớ (0-3)
    uint8_t word_pointer;               // Vị trí bắt đầu đọc (tính theo Word = 2 bytes)
    uint8_t words;                      // Số lượng Word cần đọc (1..27)
    uint8_t access_password[4];         // Mật khẩu truy cập 4 byte (mặc định 0x00 0x00 0x00 0x00)
    uint8_t data[LIBRFID_API_MAX_DATA]; // Mảng byte dữ liệu đọc được
    size_t data_length;                 // Số byte thực tế đọc được
};

struct librfid_api_write_response {
    uint8_t reader_status;              // Status byte trực tiếp từ reader
    char device_path[64];               // Thiết bị đã phản hồi
};

struct librfid_api_tag_event {
    uint8_t reader_serial[7];           // Serial 7 byte của reader
    uint8_t tag_type;                   // Loại thẻ
    uint8_t antenna;                    // Cổng ăng-ten nhận thẻ
    uint8_t rssi_raw;                   // Cường độ tín hiệu nhận được (RSSI thô)
    uint8_t epc[LIBRFID_API_MAX_EPC];   // Chuỗi mã EPC của thẻ
    size_t epc_length;                  // Độ dài EPC (byte)
    char device_path[64];               // Thiết bị đã phản hồi
};

/* Opens the vendor HID interface and sets default Answer Mode. */
int librfid_api_open(struct librfid_api_reader **reader);
void librfid_api_close(struct librfid_api_reader *reader);

/* Configures reader WorkMode (0 = Answer Mode, 1 = Active Mode). */
int librfid_api_set_work_mode(struct librfid_api_reader *reader,
                              uint8_t mode,
                              int timeout_ms);

/* Enables/disables the reader's tag-operation buzzer through command 0x21. */
int librfid_api_set_buzzer(struct librfid_api_reader *reader,
                           bool enabled,
                           int timeout_ms);

/* Configures reader RF transmit power (dBm, 0..30) through command 0x21. */
int librfid_api_set_power(struct librfid_api_reader *reader,
                          uint8_t power_dbm,
                          int timeout_ms);

/* Configures EPC de-duplication debounce filter time (ms, 0 = disable filter). */
int librfid_api_set_debounce(struct librfid_api_reader *reader,
                             uint32_t debounce_ms);



/* Starts/stops the RF inventory loop. These calls do not change WorkMode. */
int librfid_api_start_inventory(struct librfid_api_reader *reader, int timeout_ms);
int librfid_api_stop_inventory(struct librfid_api_reader *reader, int timeout_ms);

/* Waits for and parses one ActiveMode tag event (command 0x45). */
int librfid_api_next_tag_event(struct librfid_api_reader *reader,
                               struct librfid_api_tag_event *event,
                               int timeout_ms);

/*
 * Performs one EPC Gen2 Read command. Calls on one context are serialized by C mutex.
 */
int librfid_api_read(struct librfid_api_reader *reader,
                     const struct librfid_api_read_request *request,
                     struct librfid_api_read_response *response,
                     int timeout_ms);

/*
 * Performs one EPC Gen2 Write command. Calls on one context are serialized by C mutex.
 */
int librfid_api_write(struct librfid_api_reader *reader,
                      const struct librfid_api_write_request *request,
                      struct librfid_api_write_response *response,
                      int timeout_ms);

const char *librfid_api_status_name(int status);

#ifdef __cplusplus
}
#endif

#endif
