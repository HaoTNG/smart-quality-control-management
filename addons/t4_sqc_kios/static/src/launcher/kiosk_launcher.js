/** @odoo-module **/

import { Component } from '@odoo/owl';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';

export class KioskLauncher extends Component {
    static template = 't4_sqc_kios.KioskLauncher';

    setup() {   
        this.action = useService('action');
    }

    get baseUrl() {
        return `${window.location.origin}/sqc-kiosk/connect`;
    }

    async copyUrl(url, event) {
        const button = event?.currentTarget;
        const originalLabel = button?.textContent || 'Sao chép URL';
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(url);
            } else {
                const textarea = document.createElement('textarea');
                textarea.value = url;
                textarea.setAttribute('readonly', '');
                textarea.style.position = 'fixed';
                textarea.style.opacity = '0';
                document.body.appendChild(textarea);
                textarea.select();
                if (!document.execCommand('copy')) throw new Error('copy failed');
                textarea.remove();
            }
            if (button) {
                button.textContent = 'Đã sao chép';
                button.classList.add('is-copied');
                window.setTimeout(() => {
                    button.textContent = originalLabel;
                    button.classList.remove('is-copied');
                }, 1600);
            }
        } catch {
            if (button) button.textContent = 'Không thể sao chép';
        }
    }

    openDevices() {
        this.action.doAction('t4_sqc_kios.action_t4_sqc_kiosk_device');
    }

}

registry.category('actions').add('sqc_kiosk_launcher', KioskLauncher);