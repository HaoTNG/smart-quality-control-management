# t4_sqc

SMART Quality Control - Odoo 19.

## KCS data flow used by the Kiosk

Runtime Kiosk UI is provided by `t4_sqc_kios`; this module provides the business data and workflow:

`UUID Kiosk -> KCS Plan -> Product/Variant -> KCS Document -> Inspection Check (toàn bộ lỗi đang sử dụng) -> KCS Result`

The Kiosk UUID/device configuration is stored by `t4_sqc_kios`. The Plan/Document/Inspection/Result models in this module remain the source of truth for KCS business data.

## KCS Plan

A Plan contains:

- Nhà xưởng
- Chuyền
- Sản phẩm
- Variant
- Tài liệu KCS
- Thời gian bắt đầu/kết thúc
- Trạng thái

If `document_id` is empty, `_find_kcs_document()` first prefers a Variant-specific document, then the Product Template document.

## KCS Document and Process

A KCS Document contains Document lines:

- Category lỗi
- Mã lỗi
- Vị trí kiểm tra
- Hướng dẫn kiểm tra

Công đoạn KCS không còn là chức năng người dùng (không có menu, không cấu hình trong Tài liệu KCS). Mỗi lượt KCS tự tạo một công đoạn kỹ thuật nội bộ `KCS-TONG`; Kiosk hiển thị **toàn bộ lỗi đang sử dụng trong hệ thống** (mỗi lỗi một dòng, nhóm theo Category của lỗi). Document line, nếu có, chỉ cung cấp hướng dẫn kiểm tra cho lỗi tương ứng.

## Inspection workflow

`pending -> checking -> repair <-> recheck -> done`

Each `t4.sqc.inspection.check` records PASS/FAIL, location, note, image and the employee who answered it.

## Result

`t4.sqc.result` is the saved KCS snapshot created by the Kiosk after the second RFID scan. Failed Inspection checks become Result defect lines.
