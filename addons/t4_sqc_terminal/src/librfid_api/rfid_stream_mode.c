#include "rfid_stream_mode.h"
#include "reader_context.h"
#include "rfid_transport.h"
#include "rfid_filter.h"
#include <stdio.h>
#include <string.h>
#include <time.h>

#define CMD_SET_PARAMS 0x21     // Lệnh ghi tham số cấu hình (WorkMode / Buzzer / dBm)
#define CMD_START 0x01          // Lệnh bắt đầu quét liên tục (Start Inventory)
#define CMD_STOP 0x40           // Lệnh dừng quét (Stop Inventory)
#define CMD_EVENT 0x45          // Mã Event reader tự động gửi về khi phát hiện thẻ

static uint64_t get_time_ms_internal(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)ts.tv_nsec / 1000000ULL;
}

int librfid_api_set_debounce(struct librfid_api_reader*r, uint32_t debounce_ms) {
    if (!r) return 1;
    rfid_filter_set_debounce(&r->filter_ctx, debounce_ms);
    return 0;
}

int librfid_api_next_tag_event(struct librfid_api_reader*r,struct librfid_api_tag_event*e,int t) {
    /*
        Hàm cốt lõi phục vụ tính năng Streaming WebSocket.
        Tích hợp bộ lọc khử trùng C rfid_de_duplication().
    */
    if(!r||!e||t<1)return 1;            // kiểm tra và báo lỗi nếu có.

    int remaining_ms = t;
    uint64_t start_ms = get_time_ms_internal();

    while (remaining_ms > 0) {
        uint8_t f[RFID_FRAME_MAX]={0};
        memset(e, 0, sizeof*e);       // Xóa sạch struct e về 0 trước khi ghi dữ liệu mới.
        
        pthread_mutex_lock(&r->lock);   // kích hoạt mutex.      
        int n=rfid_transport_wait(r->fd,CMD_EVENT,f,sizeof f,remaining_ms);    // lắng nghe gói tin 0x45 chủ động từ reader gửi lên    
        pthread_mutex_unlock(&r->lock); // đóng mutex.

        if(n<20)return n==5?5:4;    // Nếu độ dài trả về n < 20 bytes (không đủ cho 1 event thẻ chuẩn), 
                                    // trả về mã lỗi 5 (Timeout) hoặc 4 (Transport Failed).
        if(f[6]!=1||!f[14])return 7;    // Byte f[6] phải là 0x01 (Success) và 
                                        // f[14] (Số thẻ trong record) phải > 0. Nếu không, trả về lỗi 7 (TAG_ERROR).
        
        size_t l=f[15];     // gán l = độ dài của record
        if(l<4||16+l>(size_t)n-1)return 6;  // kiểm tra độ dài nếu sai -> báo lỗi 06: LIBRFID_API_INVALID_REPLY
        
        size_t epc=l-3;     // độ dài mặc định của EPC = len record - 3.
        if(epc>sizeof e->epc)return 8;      // Kiềm tra tràn bộ nhớ

        // Áp dụng bộ lọc khử trùng EPC rfid_de_duplication()
        if (rfid_de_duplication(&r->filter_ctx, f + 18, epc)) {
            // Thẻ bị trùng lặp trong khoảng thời gian debounce -> Bỏ qua và tiếp tục lắng nghe thẻ mới
            uint64_t now_ms = get_time_ms_internal();
            uint64_t elapsed = now_ms - start_ms;
            if (elapsed >= (uint64_t)t) return 5; // Timeout
            remaining_ms = t - (int)elapsed;
            continue;
        }

        // Phát hiện thẻ mới / thẻ hợp lệ! Ghi nhận dữ liệu
        memcpy(e->reader_serial,f+7,7);     // Offset 7..13: 7 byte Serial đầu đọc
        e->tag_type=f[16];                  // Offset 16: Tag Type
        e->antenna=f[17];                   // Offset 17: Cổng ăng-ten
        memcpy(e->epc,f+18,epc);            // Offset 18..: Chuỗi byte EPC
        e->epc_length=epc;                  // Lưu độ dài EPC thực tế
        e->rssi_raw=f[15+l];                // Byte cuối của Record: Cường độ tín hiệu RSSI
        snprintf(e->device_path,sizeof e->device_path,"%s",r->device_path);

        return 0; // Thành công
    }

    return 5; // Timeout
}


/*
    Byte thứ 3 (index 3): Dành cho WorkMode (0x00: AnswerMode, 0x01: ActiveMode).
    Byte thứ 7 (index 7): Dành cho Buzzer (0x00: Tắt còi, 0x01: Bật còi).
*/

/*
    MUTEX là Mutual Exclusion (loại trừ lẫn nhau) tức là kiểm soát không cho
    nhiều luồng có thể truy cập và cùng chỉnh sửa 1 file.
*/

static const uint8_t params[]={0xD3,0x55,0,0,0,0,0x0F,0,0,0x31,0x80,0,0,0,0x0A,1,0,0};

//                  -----------------------------------------

static int control (struct librfid_api_reader*r,
                    uint8_t c,
                    const uint8_t*p,
                    size_t z,
                    uint8_t expected,
                    int t) 
{
    
    /*
        Hàm trợ lý gửi lệnh có Mutex + báo lỗi nếu có
    */

    if(!r||t<1)return 1;            // Kiểm tra tham số đầu vào an toàn (r không NULL, t timeout > 0)
    
    uint8_t f[RFID_FRAME_MAX]={0}; 

    pthread_mutex_lock(&r->lock);                           // Đảm bảo tại 1 thời điểm 
    int n=rfid_transport_send(r->fd,c,p,z,f,sizeof f,t);    // chỉ có đúng 1 lệnh được gửi xuống thiết bị qua cổng USB,
    pthread_mutex_unlock(&r->lock);                         // ngăn cản hoàn toàn việc 2 thread ghi đè byte lên nhau.

    if(n<8)return n==5?5:4;     // Nếu số byte trả về n < 8 (không đủ độ dài 1 CT frame hoàn chỉnh),
                                // phân loại trả về mã lỗi 5 (TIMEOUT) hoặc 4 (TRANSPORT_FAILED).
    return f[6]==expected?0:7;  // 0: Success (OK), 7: Tag Error / Reader Error Status
    /*
        Byte f[6] trong CT frame chính là Reader Status Byte. 
        Nếu f[6] trùng khớp với giá trị mong đợi expected (thường là 0x01 hoặc 0x00), 
        trả về 0 (LIBRFID_API_OK), ngược lại trả về 7 (LIBRFID_API_TAG_ERROR).
    */
}

//              -------------------------------------------------------

int librfid_api_set_work_mode(struct librfid_api_reader*r,uint8_t m,int t) {
    if(m>1)return 1;                // chỉ có 2 mode 0x00: AnswerMode, 0x01: ActiveMode -> m>1 -> báo lỗi
    
    uint8_t p[sizeof params];       
    memcpy(p,params,sizeof p);      // copy toàn bộ lệnh chuẩn vào p. chỉ thay đổi byte cần thay đổi trước khi gửi.
    p[3]=m;                         // thay đổi lệnh chuẩn. ở đây byte thứ 3 là byte điều khiển workmode.
    p[6]=r->power_dbm;              // giữ nguyên công suất anten hiện tại (dBm) tại byte thứ 6 (index 6)
    p[7]=r->buzzer_enabled?1:0;/* Windows-confirmed: command 0x21 returns status 0x01. */
    int s=control(r,CMD_SET_PARAMS,p,sizeof p,1,t);     // thực hiện gửi lệnh p. qua kênh có mutex.
    if(!s)r->work_mode=m;             // cập nhật context nếu thành công
    return s;
}

int librfid_api_set_buzzer(struct librfid_api_reader*r,bool enabled,int t) {
    if(!r) return 1;            // context lỗi -> báo lỗi LIBRFID_API_INVALID_ARGUMENT
    
    uint8_t p[sizeof params];   
    memcpy(p,params,sizeof p);  // copy toàn bộ lệnh chuẩn vào p. chỉ thay đổi byte cần thay đổi trước khi gửi.
    p[3]=r->work_mode;          // set cmd workmode hiện tại của r.
    p[6]=r->power_dbm;          // giữ nguyên công suất anten hiện tại (dBm) tại byte thứ 6 (index 6)
    p[7]=enabled?1:0;           // bật/tắt buzzer. byte thứ 7 (index 7) là byte quy định buzzer
    int s=control(r,CMD_SET_PARAMS,p,sizeof p,1,t);     // thực hiện gửi lệnh p. qua kênh có mutex.
    if(!s)r->buzzer_enabled=enabled;        // cập nhật context nếu thành công.
    return s;
}

int librfid_api_set_power(struct librfid_api_reader*r,uint8_t power_dbm,int t) {
    if(!r || power_dbm > 30) return 1; // Giới hạn công suất tối đa 30 dBm
    
    uint8_t p[sizeof params];   
    memcpy(p,params,sizeof p);  // copy toàn bộ lệnh chuẩn vào p.
    p[3]=r->work_mode;          // giữ nguyên workmode hiện tại
    p[6]=power_dbm;             // gán công suất dBm mới vào byte thứ 6 (index 6)
    p[7]=r->buzzer_enabled?1:0; // giữ nguyên buzzer hiện tại
    int s=control(r,CMD_SET_PARAMS,p,sizeof p,1,t);     // thực hiện gửi lệnh p qua kênh mutex
    if(!s)r->power_dbm=power_dbm;                       // cập nhật context nếu thành công
    return s;
}


//              -------------------------------------------------------

int librfid_api_start_inventory(struct librfid_api_reader*r,int t) {

    /*
         Gửi lệnh 0x01 với 3 byte zero payload. Reader chuyển sang trạng thái phát sóng liên tục.
    */

    uint8_t p[3]={0};
    return control(r,CMD_START,p,3,0,t);
}

int librfid_api_stop_inventory(struct librfid_api_reader*r,int t) {

    /*
        Gửi lệnh 0x40 để yêu cầu reader ngưng phát sóng.
    */

    return control(r,CMD_STOP,0,0,0,t);
}

