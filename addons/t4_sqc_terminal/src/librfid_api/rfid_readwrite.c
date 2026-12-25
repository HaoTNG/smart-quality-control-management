#include "rfid_readwrite.h"
#include "reader_context.h"
#include "rfid_transport.h"
#include <stdio.h>
#include <string.h>

/*
    Hàm đọc dữ liệu từ Memory Bank của thẻ Gen2 (Command 0x02)
    Hỗ trợ đọc các bank: 0 (Reserved), 1 (EPC), 2 (TID), 3 (User)
*/
int librfid_api_read(struct librfid_api_reader*r,
                    const struct librfid_api_read_request*q,
                    struct librfid_api_read_response*x,
                    int t) 
{
    // Kiểm tra tính hợp lệ của tham số đầu vào (Validation)
    if
    (
        !r ||                   // Context reader phải khác NULL
        !q ||                   // Struct request phải khác NULL
        !x ||                   // Struct response phải khác NULL
        q->bank>3 ||            // Bank chỉ từ 0..3 (Reserved, EPC, TID, User)
        !q->words ||            // Số word cần đọc phải > 0
        q->words>27 ||          // Giới hạn tối đa 27 words (54 bytes) cho vừa 1 HID report
        t<1                     // Timeout phải > 0ms
    ) return 1;                 // Trả về lỗi 1: LIBRFID_API_INVALID_ARGUMENT

    // Đóng gói 7 byte payload cho Command 0x02 (Gen2 Read)
    uint8_t p[7]=
    {
        q->bank,                // Byte 0: Bank nhớ cần đọc (0..3)
        q->word_pointer,        // Byte 1: Con trỏ vị trí Word bắt đầu đọc
        q->words,               // Byte 2: Số lượng Word cần đọc
        q->access_password[0],  // Byte 3..6: Access Password 4 bytes (mặc định 0x00000000)
        q->access_password[1],
        q->access_password[2],
        q->access_password[3]
    };
                
    uint8_t f[63]={0};          // Mảng chứa CT frame nhận về từ reader

    memset(x,0,sizeof*x);       // Xóa sạch struct response x về 0 trước khi nạp dữ liệu

    pthread_mutex_lock(&r->lock);                           // Khóa Mutex bảo vệ I/O
    int n=rfid_transport_send(r->fd,2,p,7,f,63,t);         // Gửi Command 0x02 qua USB HID
    pthread_mutex_unlock(&r->lock);                         // Mở khóa Mutex

    if(n<8)return n==5?5:4;     // Nếu n < 8 byte (không đủ độ dài CT frame), trả về 5 (Timeout) hoặc 4 (Transport Failed)
    
    x->reader_status=f[6];      // Byte f[6] chứa Reader Status (0x01 là đọc thẻ thành công)
    
    size_t z=n-8;               // Tính độ dài dữ liệu byte thực tế trả về từ thẻ (Tổng bytes - 8 byte header/checksum)
    if(z>54)return 8;           // Trả về lỗi 8: LIBRFID_API_BUFFER_TOO_SMALL nếu dữ liệu vượt quá 54 bytes
    
    memcpy(x->data,f+7,z);      // Copy z bytes dữ liệu từ offset f[7] vào mảng response x->data
    x->data_length=z;           // Lưu độ dài dữ liệu thực tế vào data_length
    snprintf(x->device_path,64,"%s",r->device_path); // Ghi đường dẫn thiết bị hidraw
    
    return x->reader_status==1?0:7; // Nếu reader_status == 1 trả về 0 (OK), ngược lại trả về 7 (TAG_ERROR)
}



/*
    Hàm ghi dữ liệu vào Memory Bank của thẻ Gen2 (Command 0x03 / 0x04)
    Chỉ hỗ trợ ghi vào: Bank 1 (EPC) hoặc Bank 3 (User)
*/
int librfid_api_write(struct librfid_api_reader*r,
                    const struct librfid_api_write_request*q,
                    struct librfid_api_write_response*x,
                    int t) 
{
    // Kiểm tra tính hợp lệ của tham số đầu vào (Validation)
    if
    (
        !r ||                   // Context reader phải khác NULL
        !q ||                   // Struct request phải khác NULL
        !x ||                   // Struct response phải khác NULL
        !(q->bank==1 ||         // Ràng buộc nghiêm ngặt: Chỉ cho phép ghi Bank 1 (EPC)
        q->bank==3) ||          // hoặc Bank 3 (User). Không cho phép ghi Bank 2 (TID - Read Only)
        !q->words ||            // Số word ghi phải > 0
        q->words>24 ||          // Giới hạn ghi tối đa 24 words (48 bytes)
        q->data_length!=(size_t)q->words*2 || // Số byte data phải bằng đúng 2 lần số words (1 word = 2 bytes)
        t<1                     // Timeout phải > 0ms
    ) return 1;                 // Trả về lỗi 1: LIBRFID_API_INVALID_ARGUMENT
    
    uint8_t p[55]={0},f[63]={0}; // Mảng p chứa payload ghi (tối đa 55 bytes), f chứa CT frame phản hồi
    p[0]=q->bank;                // Byte 0: Bank cần ghi (1 hoặc 3)
    p[1]=q->word_pointer;        // Byte 1: Con trỏ vị trí Word bắt đầu ghi
    p[2]=q->words;               // Byte 2: Số lượng Word cần ghi
    memcpy(p+3,q->access_password,4); // Byte 3..6: Access Password 4 bytes
    memcpy(p+7,q->data,q->data_length); // Byte 7..: Dữ liệu byte thực tế nạp vào thẻ

    pthread_mutex_lock(&r->lock); // Khóa Mutex bảo vệ I/O
    // Gửi lệnh Ghi Gen2: Luôn sử dụng Command 0x03 cho tất cả các Memory Bank (EPC, User, Reserved)
    int n=rfid_transport_send(r->fd,3,p,7+q->data_length,f,63,t);
    pthread_mutex_unlock(&r->lock); // Mở khóa Mutex

    if(n<8)return n==5?5:4;     // Kiểm tra độ dài CT frame trả về

    x->reader_status=f[6];      // Byte f[6] chứa Reader Status phản hồi từ thiết bị
    snprintf(x->device_path,64,"%s",r->device_path); // Ghi đường dẫn thiết bị hidraw
    
    return x->reader_status==1?0:7; // Nếu reader_status == 1 trả về 0 (OK), ngược lại trả về 7 (TAG_ERROR)
}

