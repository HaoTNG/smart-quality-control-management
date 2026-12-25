#include "librfid_api.h"
#include "reader_context.h"
#include "rfid_transport.h"
#include "rfid_stream_mode.h"
#include <stdlib.h>
#include <unistd.h>

int librfid_api_open(struct librfid_api_reader **out) {
    if (!out) return LIBRFID_API_INVALID_ARGUMENT;
    *out = NULL;
    struct librfid_api_reader *reader = calloc(1, sizeof(*reader));     // cấp bộ heap cho reader
    if (!reader) return LIBRFID_API_TRANSPORT_FAILED;                   // cấp thất bại

    int fd = rfid_transport_open(reader->device_path, sizeof(reader->device_path));
    /*
        mở file phần cứng và lưu vào device_path
        lấy dc 2 thông số là fd và device_path 
    */

    if (fd < 0) {   // báo lỗi lấy fd thất bạn
        int status = -fd;
        free(reader); 
        return status;
    }
    reader->fd = fd;
    reader->power_dbm = 15; // Công suất mặc định ban đầu là 15 dBm (0x0F)
    rfid_filter_init(&reader->filter_ctx, 0); // Khởi tạo mặc định 0ms (RAW Mode: C HAL truyền toàn bộ event lên Python)


    if (pthread_mutex_init(&reader->lock, NULL)) {      // hàm pthread_mutex_init khởi tạo mutex 

        close(fd);                                      // báo lỗi nếu thất bạn
        free(reader);                                   // lưu vào biến "lock"
        return LIBRFID_API_TRANSPORT_FAILED; 
    }
    /* Preserve the public contract: a newly opened context starts in AnswerMode. */
    // lấy work_mode của fd
    int status = librfid_api_set_work_mode(reader, LIBRFID_API_MODE_ANSWER, 1500);
    if (status != LIBRFID_API_OK) { // báo lỗi nếu lấy work_mode thất bạn 
        pthread_mutex_destroy(&reader->lock); 
        close(fd); 
        free(reader); 
        return status; 
    }

    *out = reader;
    /*
        sau khi lấy được hết các thông số của struct librfid_api_reader
        thì gán lại vào out.
    */
    return LIBRFID_API_OK;
}

void librfid_api_close(struct librfid_api_reader *reader) {
    if (!reader) return; 
    pthread_mutex_lock(&reader->lock); 
    close(reader->fd); 
    pthread_mutex_unlock(&reader->lock); 
    pthread_mutex_destroy(&reader->lock); 
    free(reader); 
}

const char *librfid_api_status_name(int s) { 
    static const char *n[]={"ok","invalid_argument","reader_not_found","reader_open_failed","transport_failed","timeout","invalid_reply","tag_error","buffer_too_small"}; 
    return s>=0&&s<9?n[s]:"unknown"; 
}
