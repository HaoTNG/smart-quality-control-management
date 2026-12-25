# Kiosk device state model

A kiosk device has three independent dimensions. They must not be inferred from one another.

## Asset status

`status` describes the physical asset:

- `in_stock`: registered but not handed over
- `in_use`: available for kiosk work
- `maintenance`: temporarily unavailable
- `broken`: unavailable because of a fault
- `retired`: no longer active

Asset status changes only through the device workflow. A missed heartbeat does not change it.

## Configuration and terminal state

Configuration records whether the device has been configured with its workshop and production line. Terminal disablement is represented separately as `operational_status = disabled`; it does not erase the terminal credential. Retirement and archiving revoke the credential and close active sessions.

The kiosk is available only when the device is configured, has `status = in_use`, and is not disabled.

## Connection state

Connection state is derived from the most recent valid employee-session activity:

```text
last_seen <= online threshold       -> online
online threshold < last_seen <= offline threshold -> warning
last_seen > offline threshold       -> offline
no valid employee activity           -> unknown
```

This is a derived monitoring value. It must never be used to transition the physical asset to `broken` or `retired`.

## Session transitions

A device can have at most one open employee session. Replacing a session closes the old record with reason `replaced`; timeout and explicit logout close it with their respective reasons. Closing a session does not close an in-progress inspection, which can be restored by scanning the same RFID tag again.

When changing this model, update the transition methods, views, migration scripts, and kiosk API contract together.
