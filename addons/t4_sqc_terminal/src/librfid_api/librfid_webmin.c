#define _POSIX_C_SOURCE 200809L
#include "librfid_webmin.h"
#include "reader_context.h"
#include "rfid_transport.h"
#include "rfid_stream_mode.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <pthread.h>

/*
 * =====================================================================================
 * LIBRFID WEBMIN MODULE
 * File: src/librfid_api/librfid_webmin.c
 * 
 * Mô tả: Triển khai Flow kết nối phần cứng RFID dựa trên danh sách trắng (Whitelist)
 * các mã định danh thiết bị (Device IDs) truyền từ tầng Python/Webmin.
 * Tận dụng hàm rfid_transport_open_with_whitelist trong rfid_transport.c để mở cổng.
 * =====================================================================================
 */

int librfid_webmin_connect_by_whitelist(
    const struct librfid_webmin_connect_request *request,
    struct librfid_webmin_connect_response *response,
    struct librfid_api_reader **out_reader
) {
    if (!response) return LIBRFID_API_INVALID_ARGUMENT;
    memset(response, 0, sizeof(*response));

    if (!request || !request->allowed_list || request->allowed_count == 0 || !out_reader) {
        response->status_code = LIBRFID_API_INVALID_ARGUMENT;
        snprintf(response->message, sizeof(response->message), 
                 "Lỗi: Danh sách ID thiết bị từ Webmin rỗng hoặc tham số không hợp lệ.");
        return LIBRFID_API_INVALID_ARGUMENT;
    }

    *out_reader = NULL;
    char dev_path[64] = {0};

    // Gọi rfid_transport_open_with_whitelist trong rfid_transport.c để mở phần cứng khớp Whitelist
    int fd = rfid_transport_open_with_whitelist(request->allowed_list, request->allowed_count, dev_path, sizeof(dev_path));
    if (fd < 0) {
        int status = -fd;
        response->status_code = status;
        if (status == LIBRFID_API_READER_OPEN_FAILED) {
            snprintf(response->message, sizeof(response->message),
                     "Tìm thấy thiết bị khớp Whitelist tại %s nhưng không thể mở file (thiếu quyền sudo hoặc bị lock).",
                     dev_path);
        } else {
            snprintf(response->message, sizeof(response->message),
                     "Không thể kết nối: Không tìm thấy thiết bị phần cứng nào khớp với danh sách %zu ID từ Webmin.",
                     request->allowed_count);
        }
        return status;
    }

    // Cấp phát và khởi tạo reader context
    struct librfid_api_reader *reader = calloc(1, sizeof(*reader));
    if (!reader) {
        close(fd);
        response->status_code = LIBRFID_API_TRANSPORT_FAILED;
        snprintf(response->message, sizeof(response->message), "Lỗi cấp phát bộ nhớ RAM cho Reader Context.");
        return LIBRFID_API_TRANSPORT_FAILED;
    }

    reader->fd = fd;
    reader->power_dbm = 15; // Mặc định 15 dBm
    rfid_filter_init(&reader->filter_ctx, 0); // Khởi tạo mặc định 0ms (RAW Mode: C HAL truyền toàn bộ event lên Python)
    snprintf(reader->device_path, sizeof(reader->device_path), "%s", dev_path);



    if (pthread_mutex_init(&reader->lock, NULL) != 0) {
        close(fd);
        free(reader);
        response->status_code = LIBRFID_API_TRANSPORT_FAILED;
        snprintf(response->message, sizeof(response->message), "Lỗi khởi tạo Mutex cho Reader Context.");
        return LIBRFID_API_TRANSPORT_FAILED;
    }

    // Thiết lập chế độ mặc định (AnswerMode)
    int mode_status = librfid_api_set_work_mode(reader, LIBRFID_API_MODE_ANSWER, 1500);
    if (mode_status != LIBRFID_API_OK) {
        pthread_mutex_destroy(&reader->lock);
        close(fd);
        free(reader);
        response->status_code = mode_status;
        snprintf(response->message, sizeof(response->message), "Lỗi thiết lập WorkMode ban đầu cho đầu đọc.");
        return mode_status;
    }

    response->status_code = LIBRFID_API_OK;
    snprintf(response->connected_device_path, sizeof(response->connected_device_path), "%s", dev_path);
    snprintf(response->message, sizeof(response->message), "Kết nối thành công đầu đọc RFID tại cổng %s.", dev_path);

    *out_reader = reader;
    return LIBRFID_API_OK;
}
