# T4 SQC Kiosk

Hard-coded KCS kiosk UI for Odoo 19. Không sử dụng Screen Builder.

## Luồng chính

1. Kiosk có UUID tự sinh.
2. UUID lấy Nhà xưởng, Chuyền, Vị trí và Kế hoạch KCS.
3. Kế hoạch KCS cung cấp thời gian, Sản phẩm, Variant và Tài liệu KCS.
4. Tài liệu KCS + Công đoạn KCS + Category lỗi + Document line tạo checklist.
5. Nhân viên đăng nhập -> đi thẳng vào màn hình KCS; không có màn hình thông tin thiết bị/kế hoạch trung gian.
6. Màn hình KCS ban đầu bị khóa. Checklist vẫn được render nhưng checkbox/áo không tương tác.
7. Quét RFID lần 1 -> tìm Product Item trong `stock.lot` theo Serial/RFID, lấy đúng Product/Variant + Tài liệu KCS, rồi tạo/mở `t4.sqc.inspection` và mở khóa.
8. Bấm vùng áo để lọc lỗi theo `Vị trí kiểm tra`.
9. Checkbox bỏ chọn = PASS; chọn = FAIL. Kết quả được ghi ngay vào `t4.sqc.inspection.check`.
10. Quét đúng RFID lần 2 -> chốt trực tiếp lượt KCS bằng thời gian thực của lần quét thứ 2 và tạo `t4.sqc.result`.
12. Nếu có FAIL, Result vẫn lưu snapshot và tạo Repair Task để phục vụ luồng Repair/Re-KCS hiện có.

## RFID / Product Item

RFID của sản phẩm phải tồn tại trong **Inventory > Products > Lots/Serial Numbers** dưới dạng `stock.lot` và đã được gắn với Product. Kiosk dùng quan hệ:

`RFID/Serial -> stock.lot -> product.product -> Kế hoạch KCS/Tài liệu KCS`

Cùng một RFID có thể được KCS lại sau khi đã có Result trước đó. Kết quả trước được nạp lại để nhân viên kiểm tra lại các lỗi cũ; nếu lượt/Inspection cũ đã bị xóa thì Result cũ vẫn được dùng làm lịch sử.

## Cấu hình

### Kiosk

Vào **SQC Kiosk > Kiosk Devices**:

- Tên kiosk
- UUID (tự sinh)
- Nhà xưởng
- Chuyền
- Vị trí
- Kế hoạch KCS (nên gắn trực tiếp để UUID xác định duy nhất kế hoạch)
- Sản phẩm/Variant chỉ là fallback cũ; runtime ưu tiên dữ liệu từ Plan.

Kiosk URL: `/kcs-kiosk/<UUID>`. Mở `/sqc-kiosk` sau khi terminal enrollment hoàn tất sẽ redirect tới URL UUID tương ứng.

### Nhân viên Kiosk

Vào **SQC Kiosk > Nhân viên Kiosk**:

- Chọn Employee
- Mã nhân viên Kiosk
- Mật khẩu Kiosk

Employee phải có Odoo User liên kết. Luồng login không phụ thuộc `hr.employee.barcode`, tránh vấn đề không thấy Barcode trên giao diện Employee.

### Quy trình KCS

Trong **Tài liệu KCS**:

1. Tab tiêu chí: tạo Document line gồm Category, Lỗi, Vị trí kiểm tra, Hướng dẫn.
2. Tab **Công đoạn KCS**: tạo ít nhất một công đoạn và gán Category lỗi.
3. Kiosk chỉ đưa Document line thuộc Category của công đoạn hiện tại vào checklist.

Nếu cùng một lỗi xuất hiện ở nhiều Category/Phase, vị trí của Phase hiện tại được lấy đúng từ Document line thuộc Category đó, không lấy nhầm line của Phase khác.

## API runtime

- `/kcs-kiosk/<uuid>`: màn hình hard-code.
- `/api/kcs-kiosk/context/<uuid>`: lấy context UUID/Plan/Product/Document/Process.
- `/api/kcs-kiosk/login/<uuid>`: login nhân viên Kiosk.
- `/api/kcs-kiosk/rfid/<uuid>`: RFID lần 1 / RFID lần 2.
- `/api/kcs-kiosk/check/<check_id>`: PASS/FAIL checkbox.
- `/api/kcs-kiosk/finish/<inspection_id>`: hoàn tất công đoạn.
- `/api/kcs-kiosk/state/<uuid>`: khôi phục lượt KCS đang chạy.

## Quan trọng

`t4_sqc` và `t4_sqc_kios` trước đây đều có controller `/api/kcs-kiosk/*`. Controller cũ của `t4_sqc` đã được ngắt import để tránh hai controller cùng đăng ký một URL. Runtime Kiosk hiện do `t4_sqc_kios` điều khiển, còn dữ liệu Plan/Document/Phase/Inspection/Result vẫn do `t4_sqc` cung cấp.


## UHF RFID Gateway integration

Kiosk now integrates the UHF RFID Virtual Device Hardware Gateway through `t4_sqc_kios/services/uhf_rfid_gateway.py`. Configure **URL RFID Gateway** on each Kiosk Device (default: `http://192.168.1.151:8091`).

Implemented Gateway operations:
- `GET /api/status`
- `POST /api/mode/{mode}` (`answer` / `active`)
- `POST /api/buzzer/{state}` (`on` / `off`)
- `POST /api/inventory/{action}` (`start` / `stop`)
- `POST /api/read/{bank}` (`tid`, `epc`, `user`)
- `POST /api/write/{bank}` (`epc`, `user`)
- `POST /api/webmin/connect`
- `POST /api/webmin/power/{dbm}`
- WebSocket `ws(s)://<gateway>/ws/tags` for real-time tag events.

The kiosk uses the WebSocket for a one-shot RFID scan: it switches the reader to Active Mode, starts inventory, accepts the first EPC event, stops inventory, and sends that EPC to the existing KCS flow. If WebSocket cannot be opened, it falls back to the Gateway direct EPC read API; if the Gateway is unavailable, the existing manual test-RFID modal remains available.
