# SQC Kiosk

Read-only KCS workspace for a configured kiosk device.

## Current scope

This first skeleton provides:

- Kiosk device configuration.
- Mapping from a kiosk to a `screen.builder.display`.
- Mapping from a kiosk to factory, line, product template, and optional variant.
- Reuse of the `screen_builder` display session and PIN flow.
- A public KCS route at `/kcs-kiosk/<display-slug>`.
- A read-only aggregate payload for the active KCS plan, document, checklist lines, defects, severities, and recent results.
- Touch-friendly OWL navigation between overview, plan, document, checklist, and recent results.

It does not create or update KCS results, defects, plans, or documents.

## Configuration

1. Install `screen_builder`, `t4_sqc`, and `sqc_kiosk`.
2. Create a public `screen.builder.display` and configure its PIN.
3. Create a KCS Kiosk Device under `SQC > KCS > Kiosk Devices`.
4. Select the public display, factory, line, product template, and optional variant.
5. Open `/kcs-kiosk/<display-slug>` on the kiosk device.
6. Complete the normal `screen_builder` display PIN login when redirected.

The active plan is resolved read-only using the kiosk factory, line, product, and the current time window.

## Later phases

- Operator PIN/FaceID/RFID session.
- Barcode/RFID product scan.
- Result and defect write operations through a server-side service.
- Evidence upload and audit events.
