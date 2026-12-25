/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { CharField, charField } from "@web/views/fields/char/char_field";

export class SqcBarcodeField extends CharField {
    static template = "t4_sqc.SqcBarcodeField";

    async onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            ev.stopPropagation();
            const value = this.parse(ev.target.value);
            if (value) {
                await this.props.record.update({ [this.props.name]: value });
                if (this.props.record.isNew) {
                    await this.props.record.save();
                }
            }
        }
    }

    async onBlur() {
        super.onBlur();
        const value = this.input.el ? this.parse(this.input.el.value) : "";
        if (value && this.props.record.isNew) {
            await this.props.record.update({ [this.props.name]: value });
            await this.props.record.save();
        }
    }
}

export const sqcBarcodeField = {
    ...charField,
    component: SqcBarcodeField,
    displayName: _t("SQC Barcode Autosave"),
};

registry.category("fields").add("sqc_barcode_autosave", sqcBarcodeField);
