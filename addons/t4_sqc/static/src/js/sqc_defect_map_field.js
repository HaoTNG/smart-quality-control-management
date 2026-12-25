/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Vẽ lại đúng những gì nhân viên KCS đã thấy ở Kiosk: ảnh sản phẩm (mặt
 * trước/mặt sau) với các chấm đỏ (X) tại toạ độ % đã đánh dấu lỗi
 * (`location_points`), thay vì chỉ hiện bảng dữ liệu thô.
 *
 * Bind vào field one2many `defect_line_ids`. Ảnh nền lấy qua endpoint chuẩn
 * `/web/image/<model>/<id>/<field>` của chính record Result đang mở (field
 * compute `document_image_front` / `document_image_back`), nên không cần
 * preload base64 vào form.
 */
export class SqcDefectMap extends Component {
    static template = "t4_sqc.SqcDefectMap";
    static props = { ...standardFieldProps };

    get resModel() {
        return this.props.record.resModel;
    }

    get resId() {
        return this.props.record.resId;
    }

    imageUrl(fieldName) {
        if (!this.resId) {
            return "";
        }
        // Cache-bust nhẹ theo id để tránh ảnh cũ dính lại khi chuyển record.
        return `/web/image/${this.resModel}/${this.resId}/${fieldName}?unique=${this.resId}`;
    }

    get defectLines() {
        const list = this.props.record.data[this.props.name];
        return (list && list.records)
            ? list.records.map((r) => ({ ...r.data, _resId: r.resId }))
            : [];
    }

    /**
     * Khi mở từ nút View của phiếu sửa chữa, context có `sqc_focus_line_id`:
     * chỉ lỗi đó được tô đậm, các lỗi còn lại mờ đi. Không có context thì
     * hiển thị bình thường (giống tab "Ảnh đánh dấu lỗi" của Kết quả KCS).
     */
    get focusLineId() {
        return this.props.record.context?.sqc_focus_line_id || false;
    }

    get focusLabel() {
        const id = this.focusLineId;
        if (!id) return "";
        const line = this.defectLines.find((l) => l._resId === id);
        return line ? (line.defect_label || "") : "";
    }

    pointsForSide(side) {
        const points = [];
        for (const line of this.defectLines) {
            if (!line.is_defect) continue;
            for (const point of (line.location_points || [])) {
                const pointSide = point.side === "back" ? "back" : "front";
                if (pointSide !== side) continue;
                points.push({
                    x: point.x,
                    y: point.y,
                    label: line.defect_label || "",
                    dim: !!this.focusLineId && line._resId !== this.focusLineId,
                });
            }
        }
        return points;
    }

    get frontPoints() {
        return this.pointsForSide("front");
    }

    get backPoints() {
        return this.pointsForSide("back");
    }

    get hasAnyDefect() {
        return this.defectLines.some((line) => line.is_defect);
    }
}

export const sqcDefectMap = {
    component: SqcDefectMap,
    supportedTypes: ["one2many"],
};

registry.category("fields").add("sqc_defect_map", sqcDefectMap);
