"""Webmin Hardware Administration API router (Whitelist connection & Power dBm)."""
import asyncio
import ctypes
from fastapi import APIRouter, HTTPException

from app.core.service import service
from app.core.ffi_bindings import WebminDeviceId, WebminConnectRequest, WebminConnectResponse
from app.schemas.webmin import WebminConnectBody, WebminConnectResult

router = APIRouter(tags=["4. Webmin Hardware Administration"])


def check_result(code: int):
    if code:
        raise HTTPException(503 if code in (2, 4) else 422, {"error": service.name(code), "code": code})


@router.post("/webmin/connect", response_model=WebminConnectResult)
@router.post("/api/webmin/connect", response_model=WebminConnectResult)
async def webmin_connect(body: WebminConnectBody):
    """Kết nối đầu đọc RFID theo danh sách Whitelist Hex ID từ KTV Webmin."""
    if not body.whitelist:
        raise HTTPException(400, "Danh sách Whitelist ID không được để rỗng.")

    count = len(body.whitelist)
    c_array = (WebminDeviceId * count)()

    for i, item in enumerate(body.whitelist):
        hex_clean = (item.hex_id.replace("0x", "")
                     .replace("0X", "")
                     .replace(",", "")
                     .replace(" ", "")
                     .replace("\n", "")
                     .replace("\r", "")
                     .replace("\t", ""))
        try:
            raw_bytes = bytes.fromhex(hex_clean)
        except ValueError:
            raise HTTPException(400, f"Hex ID không hợp lệ: '{item.hex_id}'")

        if len(raw_bytes) > 64:
            raise HTTPException(400, f"Hex ID quá dài ({len(raw_bytes)} bytes). Tối đa 64 bytes.")

        c_array[i].id_len = len(raw_bytes)
        for b_idx, val in enumerate(raw_bytes):
            c_array[i].id_bytes[b_idx] = val
        c_array[i].name = item.name.encode('utf-8')[:31]

    req = WebminConnectRequest(allowed_list=c_array, allowed_count=count, timeout_ms=1500)
    res = WebminConnectResponse()

    async with service.lock:
        if service.handle.value:
            service.lib.librfid_api_close(service.handle)
            service.handle = ctypes.c_void_p()
            service.inventory = False
            service.buzzer = False

        new_handle = ctypes.c_void_p()
        code = await asyncio.to_thread(
            service.lib.librfid_webmin_connect_by_whitelist,
            ctypes.byref(req),
            ctypes.byref(res),
            ctypes.byref(new_handle)
        )

        if code == 0 and new_handle.value:
            service.handle = new_handle
            service.mode = "answer"
            service.buzzer = False

        matched_hex = bytes(res.matched_id[:res.matched_id_len]).hex().upper() if res.matched_id_len else ""
        return {
            "status_code": res.status_code,
            "status_name": service.name(res.status_code),
            "message": res.message.decode('utf-8', errors='ignore'),
            "connected_path": res.connected_device_path.decode('utf-8', errors='ignore'),
            "matched_id_hex": matched_hex,
            "connected": bool(service.handle.value)
        }


@router.get("/webmin/power/{dbm}")
@router.post("/webmin/power/{dbm}")
@router.post("/api/webmin/power/{dbm}")
async def set_rf_power(dbm: int):
    """Điều chỉnh công suất phát Anten RF (0 dBm .. 30 dBm). Hỗ trợ cả GET & POST."""
    if dbm < 0 or dbm > 30:
        raise HTTPException(400, "Công suất dBm phải nằm trong khoảng từ 0 đến 30 dBm")
    check_result(await service.call(service.lib.librfid_api_set_power, dbm, 1500))
    service.power_dbm = dbm
    return {
        "connected": bool(service.handle.value),
        "mode": service.mode,
        "inventory_running": service.inventory,
        "buzzer": service.buzzer,
        "power_dbm": service.power_dbm
    }
