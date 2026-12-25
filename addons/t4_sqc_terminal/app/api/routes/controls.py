"""Operational Controls API router (WorkMode, Buzzer, Inventory)."""
from fastapi import APIRouter, HTTPException
from app.core.service import service

router = APIRouter(tags=["2. Operational Controls"])


def check_result(code: int):
    if code:
        raise HTTPException(503 if code in (2, 4) else 422, {"error": service.name(code), "code": code})


@router.get("/mode/{mode}")
@router.post("/mode/{mode}")
@router.post("/api/mode/{mode}")
async def set_mode(mode: str):
    """Chuyển đổi WorkMode của đầu đọc ('answer' hoặc 'active'). Hỗ trợ cả GET & POST."""
    mode_lower = mode.lower()
    if mode_lower not in ("answer", "active"):
        raise HTTPException(400, "invalid mode. Chỉ hỗ trợ 'answer' hoặc 'active'")
    check_result(await service.call(service.lib.librfid_api_set_work_mode, 1 if mode_lower == "active" else 0, 1500))
    service.mode = mode_lower
    service.inventory = False
    return {
        "connected": bool(service.handle.value),
        "mode": service.mode,
        "inventory_running": service.inventory,
        "buzzer": service.buzzer,
        "power_dbm": service.power_dbm
    }


@router.get("/buzzer/{state}")
@router.post("/buzzer/{state}")
@router.post("/api/buzzer/{state}")
async def set_buzzer(state: str):
    """Bật/tắt còi bíp cảnh báo phần cứng ('on' hoặc 'off'). Hỗ trợ cả GET & POST."""
    state_lower = state.lower()
    if state_lower not in ("on", "off"):
        raise HTTPException(400, "invalid buzzer state. Chỉ hỗ trợ 'on' hoặc 'off'")
    check_result(await service.call(service.lib.librfid_api_set_buzzer, state_lower == "on", 1500))
    service.buzzer = (state_lower == "on")
    return {
        "connected": bool(service.handle.value),
        "mode": service.mode,
        "inventory_running": service.inventory,
        "buzzer": service.buzzer,
        "power_dbm": service.power_dbm
    }


@router.get("/inventory/{action}")
@router.post("/inventory/{action}")
@router.post("/api/inventory/{action}")
async def control_inventory(action: str):
    """Kích hoạt ('start') hoặc dừng ('stop') quá trình quét liên tục. Hỗ trợ cả GET & POST."""
    act_lower = action.lower()
    if act_lower == "start":
        if service.mode != "active":
            raise HTTPException(409, "Cần chuyển sang ActiveMode trước khi bắt đầu quét liên tục.")
        check_result(await service.call(service.lib.librfid_api_start_inventory, 1500))
        service.inventory = True
    elif act_lower == "stop":
        check_result(await service.call(service.lib.librfid_api_stop_inventory, 1500))
        service.inventory = False
    else:
        raise HTTPException(400, "invalid action. Chỉ hỗ trợ 'start' hoặc 'stop'")

    return {
        "connected": bool(service.handle.value),
        "mode": service.mode,
        "inventory_running": service.inventory,
        "buzzer": service.buzzer,
        "power_dbm": service.power_dbm
    }


from app.schemas.reader import FilterConfigSchema


@router.get("/scan")
@router.post("/scan")
@router.post("/api/scan")
async def scan_tag(timeout_ms: int = 8000):
    """Quét 1 lần (one-shot) và trả về thông tin cả EPC và TID của thẻ RFID."""
    return await service.scan_one_shot(timeout_ms=timeout_ms)


@router.get("/filter")
async def get_filter_config():
    """Lấy cấu hình bộ lọc thẻ hiện tại ('raw' hoặc 'duplicate')."""
    return {
        "mode": service.filter_mode,
        "absence_timeout_ms": service.absence_timeout_ms
    }


@router.post("/filter")
@router.post("/api/filter")
@router.post("/api/v1/controls/filter")
async def set_filter_config(config: FilterConfigSchema):
    """Cấu hình chế độ bộ lọc thẻ ('raw' hoặc 'duplicate')."""
    mode_clean = config.mode.lower()
    if mode_clean not in ("raw", "duplicate", "dedup", "filter"):
        raise HTTPException(400, "invalid filter mode. Chỉ hỗ trợ 'raw' hoặc 'duplicate'")
    return await service.set_filter(mode_clean, config.absence_timeout_ms)


