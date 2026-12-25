/*
 * Header công khai cho Webmin C Module (librfid_webmin.h)
 * Quản lý kết nối đầu đọc RFID theo danh sách trắng (Whitelist) do KTV nạp từ Webmin.
 */
#ifndef LIBRFID_WEBMIN_H
#define LIBRFID_WEBMIN_H

#include "librfid_api.h"
#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define WEBMIN_MAX_ID_LEN 64

/**
 * Cấu trúc thông tin 1 mã định danh thiết bị do KTV khai báo trên Webmin.
 */
struct librfid_webmin_device_id {
    uint8_t id_bytes[WEBMIN_MAX_ID_LEN]; // Chuỗi byte định danh (Report Descriptor / Signature)
    size_t id_len;                        // Độ dài thực tế chuỗi byte (VD: 34 bytes)
    char name[32];                        // Tên gợi nhớ / Alias thiết bị (tùy chọn)
};

/**
 * Cấu trúc Yêu cầu kết nối gửi từ Python/Webmin xuống C.
 */
struct librfid_webmin_connect_request {
    const struct librfid_webmin_device_id *allowed_list; // Mảng chứa danh sách ID được KTV phê duyệt
    size_t allowed_count;                                 // Số lượng ID trong danh sách
    int timeout_ms;                                       // Timeout thời gian chờ (ms)
};

/**
 * Cấu trúc Phản hồi kết quả từ C về lại Python/Webmin.
 */
struct librfid_webmin_connect_response {
    int status_code;                       // Mã trạng thái (LIBRFID_API_OK, LIBRFID_API_READER_NOT_FOUND, ...)
    char connected_device_path[64];        // Cổng vật lý kết nối thành công (VD: /dev/hidraw1)
    uint8_t matched_id[WEBMIN_MAX_ID_LEN];  // Mã ID thực tế đã đối chiếu thành công
    size_t matched_id_len;                 // Độ dài mã ID đã kết nối
    char message[256];                     // Thông điệp chi tiết phản hồi lên UI Webmin
};

/**
 * Thực hiện quét toàn bộ phần cứng trên Linux và kết nối tới đầu đọc khớp với Whitelist ID.
 * 
 * @param request    Con trỏ tới Yêu cầu kết nối chứa danh sách ID từ KTV
 * @param response   Con trỏ tới struct chứa kết quả trả về cho Python
 * @param out_reader Con trỏ nhận Reader Context nếu kết nối thành công
 * @return 0 (LIBRFID_API_OK) nếu kết nối thành công, hoặc mã lỗi tương ứng
 */
int librfid_webmin_connect_by_whitelist(
    const struct librfid_webmin_connect_request *request,
    struct librfid_webmin_connect_response *response,
    struct librfid_api_reader **out_reader
);

#ifdef __cplusplus
}
#endif

#endif /* LIBRFID_WEBMIN_H */
