#define _POSIX_C_SOURCE 200809L
#include "rfid_transport.h"
#include "librfid_webmin.h"
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static const uint8_t default_d[]={

    /*  đây chính là mã định danh mặc định của thiết bị được chỉ định. */

    0x06, 0x00, 0xff, 0x09, 0x01, 0xa1, 0x01, 0x09, 0x03, 0x15, 0x00, 0x26,
    0x00, 0xff, 0x75, 0x08, 0x95, 0x40, 0x81, 0x02, 0x09, 0x04, 0x15, 0x00,
    0x26, 0x00, 0xff, 0x75, 0x08, 0x95, 0x40, 0x91, 0x02, 0xc0
};

static uint8_t ck(const uint8_t*p,size_t n) {

    /* checksum */

    unsigned s=0;
    while(n--)s+=*p++;
    return(uint8_t)-s;
}

static bool match(const char*p, const struct librfid_webmin_device_id *allowed_list, size_t allowed_count) {

    /*  Hàm so sánh thiết bị deteced với Whitelist ID được truyền vào từ Webmin (hoặc default_d nếu Whitelist rỗng) */

    uint8_t b[64];                      // khai báo mảng tạm b với độ dài 64 bytes
    int f=open(p,O_RDONLY|O_CLOEXEC);   // mở file ở chế độ đọc và bảo mật
    if(f<0)return 0;                    // không mở được thì báo lỗi "0"
    ssize_t n=read(f,b,sizeof b);       // n = độ dài của f. cắt toàn bộ f vào b.
    close(f);                           // đóng file f
    if(n<=0) return 0;

    // Nếu không truyền Whitelist (hoặc allowed_count == 0), so sánh mặc định với default_d
    if(!allowed_list || allowed_count == 0) {
        return (n==(ssize_t)sizeof default_d) && (!memcmp(b,default_d,sizeof default_d));
    }

    // Nếu có Whitelist, kiểm tra xem b có khớp với BẤT KỲ ID nào trong danh sách không
    for(size_t i=0; i<allowed_count; i++) {
        if((size_t)n == allowed_list[i].id_len && !memcmp(b, allowed_list[i].id_bytes, n)) {
            return 1; // Khớp với 1 ID hợp lệ trong Whitelist
        }
    }
    return 0;
}

/*
------------------------------------------------
            HÀM MỞ PHẦN CỨNG THEO WHITELIST
------------------------------------------------
*/

int rfid_transport_open_with_whitelist(const struct librfid_webmin_device_id *allowed_list,
                                        size_t allowed_count,
                                        char*path,size_t z) {
    for(unsigned i=0;i<256;i++) {
        /*
            duyệt qua 255 cổng hidraw từ 0-255.
            dùng hàm match để xem cổng nào đúng mã định danh được khai báo ban đầu hoặc nằm trong Whitelist.
        */
        char s[128],h[64];
        snprintf(s,sizeof s,"/sys/class/hidraw/hidraw%u/device/report_descriptor",i); // tạo path chứa file ID

        if(!match(s, allowed_list, allowed_count))continue; // không đúng ID thì đi tới cổng tiếp theo.
        
        snprintf(h,sizeof h,"/dev/hidraw%u",i); // tạo path cổng vật lý.
        
        int f=open(h,O_RDWR|O_CLOEXEC|O_NONBLOCK);
            /*
                mở cổng với 3 chế độ:
                    - đọc viết
                    - bảo bật
                    - không chặn
            */
        if(f>=0) {
            snprintf(path,z,"%s",h);    // lưu path cổng vật lý vào con trỏ "path" *đây là kết quả chính*
            return f;                   // trả về số fd.
        }
        return -LIBRFID_API_READER_OPEN_FAILED; // lỗi mở thất bại
    }
    return -LIBRFID_API_READER_NOT_FOUND;       // lỗi không tồn tại cổng theo ID
}

int rfid_transport_open(char*path,size_t z) {
    return rfid_transport_open_with_whitelist(NULL, 0, path, z);
}


static void drain(int f) {

    /* xả buffer của f */

    uint8_t b[64];                                  // khai báo buffer tạm để chứa buffer rác của f
    struct pollfd p={f,POLLIN,0};                   // khai báo cấu trúc poll
    while(poll(&p,1,0)>0 && (p.revents&POLLIN))
        /* kiểm tra gồm 2 điều kiện:
                poll(&p,1,0) -> có 1 sự kiện p đang diễn ra hay không? 
                sự kiện đang diễn ra có đúng là POLLIN hay không
                POLLIN nghĩa là trong p đang có data -> từ đó mới xóa data rác đó đi
        */
        if(read(f,b,64)<=0)                         // read() đọc dữ liệu của f và cắt toàn bộ sang b
            return;
}

/*
------------------------------------------------
            HÀM ĐỢI RESPONCE
------------------------------------------------
*/

int rfid_transport_wait(int f,uint8_t cmd,uint8_t*out,size_t cap,int to) {

    /*
        đợi, đọc dữ liệu phản hồi từ đầu đọc RFID, kiểm tra xem gói tin nhận được có hợp lệ không.
        Nếu tất cả các bài test logic đều vượt qua, 
        nó sẽ chép dữ liệu sạch vào mảng out và trả về độ dài dữ liệu thu được.
    */

    struct pollfd p={f,POLLIN,0};   // khai báo cấu trúc poll

    while(to>0){        // kiểm tra time out.
        int t=to>200?200:to;
        int q=poll(&p,1,t);
        to-=t;
        if(q<0){
            if(errno==EINTR)continue;   // Lỗi do hệ thống bị ngắt giữa chừng -> Bỏ qua, thử lại
            return 4;                   // Lỗi phần cứng nặng -> Thoát ngay và báo lỗi mã 4
        }
        if(!q || !(p.revents&POLLIN)) continue; // Không có dữ liệu hoặc hết 200ms -> Tiếp tục đợi vòng sau

        // vượt qua các điều kiện -> tiến hành ghép frame.
        uint8_t r[64];              // tạo buffer
        ssize_t n=read(f,r,64);     // cắt toàn bộ 64 bytes nội dung vào r[]
        
        if(n<0){                        // nếu không đọc được fd 
            if(errno==EAGAIN)continue;  // Bộ đệm trống tạm thời (đối với non-blocking) -> Thử lại
            return 4;                   // else báo lỗi mã 04.
        }
        if(n<9)continue;                // Một gói tin RFID hợp lệ tối thiểu phải dài 9 bytes. Ngắn hơn -> Rác, bỏ qua.
        
        size_t a=r[0]; // Byte đầu tiên r[0] đại diện cho độ dài của dữ liệu thật phía sau
        if(a>(size_t)n-1) a=n-1; // Giới hạn an toàn, đảm bảo biến 'a' không vượt quá số byte thực tế đọc được
        uint8_t*x=r+1; // Con trỏ x trỏ vào r[1] - đây chính là điểm bắt đầu của "ruột" gói tin RFID thật sự

        if(a<8||x[0]!='C'||x[1]!='T')continue;
            /*
                các bài test ghi lấy data:
                    - độ dài nhỏ nhất của sequence là 8.
                    - header phải là 'CT'
            */
        size_t l=4+(((size_t)x[2]<<8)|x[3]);    // khôi phục độ dài -> đối chiếu
                                                // độ dài payload gồm 2bytes 3, 4. thực hiện cộng 2 byte này bằng cách OR.
                                                // cộng thêm 4bytes: 1byte MSB, 1 LSB, 2 bytes 'CT'

        if(l<8||l>a||l>cap||l>63||ck(x,l-1)!=x[l-1]||x[5]!=cmd)continue;
            /*
                - l < 8 hoặc l > a hoặc l > 63: Độ dài tính toán ra phải nằm trong khung logic cho phép.
                - Độ dài gói tin vượt quá dung lượng chứa tối đa (cap) của mảng out cung cấp -> Loại để chống tràn bộ nhớ. 
                - Kiểm tra checksum.
                - Kiểm tra mã lệnh.
            */
        memcpy(out,x,l); // copy toàn bộ x vào out, độ dài l
        return l;       
    }
    return 5; // Nếu chạy hết sạch thời gian tổng (to <= 0) 
              // mà không bắt được gói tin nào hợp lệ -> Trả về mã lỗi 5 (Timeout).
}

/*
------------------------------------------------
            HÀM GỬI FRAME
------------------------------------------------
*/

int rfid_transport_send(int f,uint8_t cmd,const uint8_t*p,size_t n,uint8_t*out,size_t cap,int to){
    if(n>56||(n&&!p)||to<1)return 1;
    
    uint8_t x[63]={0};      // x[63]: Mảng tạm để dựng "khung nội dung" cho gói tin RFID.
    uint8_t r[65]={0};      // Mảng hoàn chỉnh cuối cùng để gửi đi qua hàm write.
    size_t i=0,l=n+3;       // Biến chỉ số (index) dùng để theo dõi vị trí hiện tại khi ta "xếp" từng byte vào mảng x.
                            // l=n+3: Tính toán độ dài phần dữ liệu động (bao gồm n byte dữ liệu gốc, cộng thêm 3 byte dành cho: cmd, checksum, address.).

    x[i++]='S';  // Byte 0: Ký tự 'S' (Start of frame - Bắt đầu gói)
    x[i++]='W';  // Byte 1: Ký tự 'W'
    x[i++]=l>>8; // Byte 2: Byte cao (MSB) của độ dài 'l' (Phép dịch bit để tách số 16-bit)
    x[i++]=l;    // Byte 3: Byte thấp (LSB) của độ dài 'l'
    x[i++]=255;  // Byte 4: Địa chỉ thiết bị mặc định (0xFF hay 255)
    x[i++]=cmd;  // Byte 5: Mã lệnh RFID cần thực thi (ví dụ: lệnh đọc thẻ, lệnh quét...)

    if(n){
        memcpy(x+i,p,n);
        i+=n;
    }
    uint8_t c=ck(x,i);      // tính checksum
    x[i++]=c;               // lưu checksum nào byte cuối cùng của mảng tạm x
    r[1]=i;                 // byte đầu tiên của frame gửi là độ dài thực thế của sequence x.
                            // không phải r0 mà là r1 là vì mặc đinh byte đầu tiên là "report ID" mặc định = 0
    memcpy(r+2,x,i);        // sau khi gán r1 copy toàn bộ x vào r. để có 1 frame hoàn chỉnh

    drain(f);               // xóa bộ nhớ đệm
    if(write(f,r,65)!=65)return 4;  // tiến hành send frame thông qua syscall write() với fd đã xác định
                                    // nếu có lỗi gửi frame không đủ 65 byte -> return lỗi 04.

    // sau khi gửi request thì thực hiện hiện đợi responce bằng hàm "rfid_transport_wait()" 
    return rfid_transport_wait(f,cmd,out,cap,to); 
}
