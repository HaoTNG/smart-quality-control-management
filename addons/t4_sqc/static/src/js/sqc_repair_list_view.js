/** @odoo-module **/

import { onMounted, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

export class SqcRepairListController extends ListController {
    static template = "t4_sqc.SqcRepairListView";

    setup() {
        super.setup();
        this.action = useService("action");
        this.notification = useService("notification");
        this.orm = useService("orm");
        this.barcodeInputRef = useRef("repairBarcodeInput");

        onMounted(() => {
            if (this.barcodeInputRef.el) {
                this.barcodeInputRef.el.focus();
            }
        });
    }

    async onBarcodeKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            ev.stopPropagation();
            const barcode = (ev.target.value || "").trim();
            if (!barcode) return;
            ev.target.value = "";
            await this.processBarcode(barcode);
        }
    }

    async processBarcode(barcode) {
        try {
            const res = await this.orm.call("t4.sqc.result", "action_scan_repair_barcode", [barcode]);
            if (!res) return;

            if (res.type === "ir.actions.client" && res.tag === "display_notification") {
                this.notification.add(res.params.message, {
                    title: res.params.title,
                    type: res.params.type || "warning",
                    sticky: res.params.sticky !== undefined ? res.params.sticky : true,
                });
                if (res.params.next) {
                    await this.action.doAction(res.params.next);
                }
            } else if (res.type === "ir.actions.act_window") {
                await this.action.doAction(res);
            }
        } catch (error) {
            console.error("Error processing repair barcode:", error);
        }
    }
}

export const sqcRepairListView = {
    ...listView,
    Controller: SqcRepairListController,
};

registry.category("views").add("sqc_repair_list", sqcRepairListView);
