# T4 SQC Kiosk

Standalone hardcoded KCS kiosk UI for Odoo 19.

## Architecture

This module does **not** depend on Screen Builder. The kiosk screen is rendered
from a dedicated Odoo HTTP route and controlled by the module's own JavaScript
and SCSS.

## Flow

1. Open the Kiosk URL generated from `device_uid`.
2. Complete Kiosk setup if the device is still pending.
3. KCS employee login by employee code/password or card.
4. Show device, KCS plan and product context.
5. Scan RFID TID to resolve the Product Item (`stock.lot`).
6. Complete the hardcoded KCS checklist.
7. Confirm completion. No defect = PASS; selected defects = FAIL.
8. FAIL creates a Repair Task.
9. Repair employee logs in, scans/opens the task and marks it DONE.
10. The same RFID can then be scanned for Re-KCS, creating a new KCS result
    while preserving the previous inspection history.
11. History searches KCS results by RFID/Product Item.

## Kiosk URL

`http://<odoo-host>:8069/kcs-kiosk/<device_uid>`

## Notes

The visual layout follows the supplied BA mockups. Business data remains
loaded dynamically from `t4_sqc`, while the screen structure itself is fixed
in code.
