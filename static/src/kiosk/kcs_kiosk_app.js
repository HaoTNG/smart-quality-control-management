/** @odoo-module **/

import { Component, mount, onWillStart, useState } from '@odoo/owl';


class KcsKioskApp extends Component {
    static template = 'sqc_kiosk.KcsKioskApp';

    setup() {
        this.state = useState({
            loading: true,
            error: null,
            context: null,
            activePanel: 'overview',
        });
        this.slug = this.props.slug;
        onWillStart(() => this.loadContext());
    }

    async loadContext() {
        try {
            const response = await fetch(
                `/api/kcs-kiosk/context/${encodeURIComponent(this.slug)}`,
                { credentials: 'same-origin' },
            );
            const payload = await response.json();
            if (!response.ok || payload.error) {
                throw new Error(payload.error || 'Không thể tải dữ liệu KCS.');
            }
            this.state.context = payload;
        } catch (error) {
            this.state.error = error.message;
        } finally {
            this.state.loading = false;
        }
    }

    openPanel(panel) {
        this.state.activePanel = panel;
    }

    get context() {
        return this.state.context || {};
    }

    get panelTitle() {
        return {
            overview: 'Tổng quan KCS',
            plan: 'Kế hoạch KCS',
            document: 'Tài liệu KCS',
            checklist: 'Tiêu chí kiểm tra',
            results: 'Kết quả gần đây',
        }[this.state.activePanel] || 'Tổng quan KCS';
    }
}

function mountKiosk() {
    const root = document.querySelector('#sqc_kiosk_root');
    if (!root) {
        return;
    }
    mount(KcsKioskApp, root, {
        props: {
            slug: root.dataset.slug,
        },
    });
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mountKiosk);
} else {
    mountKiosk();
}
