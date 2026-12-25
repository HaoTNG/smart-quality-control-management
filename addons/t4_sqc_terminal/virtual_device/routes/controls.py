"""Operational controls route for virtual RFID device."""
from fastapi import APIRouter, HTTPException
from virtual_device.mock_service import mock_service

router = APIRouter(tags=["2. Operational Controls"])


@router.get("/mode/{mode}")
@router.post("/mode/{mode}")
@router.post("/api/mode/{mode}")
async def set_mode(mode: str):
    """Chuyển đổi WorkMode giả lập (answer / active)."""
    mode_lower = mode.lower()
    if mode_lower not in ("answer", "active"):
        raise HTTPException(400, "invalid mode. Chỉ hỗ trợ 'answer' hoặc 'active'")
    mock_service.mode = mode_lower
    mock_service.inventory_running = False
    return await get_status_dict()


@router.get("/buzzer/{state}")
@router.post("/buzzer/{state}")
@router.post("/api/buzzer/{state}")
async def set_buzzer(state: str):
    """Bật/tắt còi bíp giả lập (on / off)."""
    state_lower = state.lower()
    if state_lower not in ("on", "off"):
        raise HTTPException(400, "invalid buzzer state. Chỉ hỗ trợ 'on' hoặc 'off'")
    mock_service.buzzer = (state_lower == "on")
    return await get_status_dict()


@router.get("/inventory/{action}")
@router.post("/inventory/{action}")
@router.post("/api/inventory/{action}")
async def control_inventory(action: str):
    """Kích hoạt (start) hoặc dừng (stop) quét liên tục giả lập."""
    act_lower = action.lower()
    if act_lower == "start":
        if mock_service.mode != "active":
            raise HTTPException(409, "Cần chuyển sang ActiveMode trước khi bắt đầu quét liên tục.")
        mock_service.inventory_running = True
    elif act_lower == "stop":
        mock_service.inventory_running = False
    else:
        raise HTTPException(400, "invalid action. Chỉ hỗ trợ 'start' hoặc 'stop'")

    return await get_status_dict()


async def get_status_dict():
    return {
        "connected": mock_service.connected,
        "mode": mock_service.mode,
        "inventory_running": mock_service.inventory_running,
        "buzzer": mock_service.buzzer,
        "power_dbm": mock_service.power_dbm,
        "device_path": mock_service.device_path
    }


from app.schemas.reader import FilterConfigSchema


@router.get("/scan")
@router.post("/scan")
@router.post("/api/scan")
async def scan_tag(timeout_ms: int = 8000):
    """Mô phỏng quét 1 lần (one-shot) trả về cả EPC và TID cho Virtual Device."""
    return await mock_service.scan_one_shot(timeout_ms=timeout_ms)


@router.get("/filter")
async def get_filter_config():
    """Lấy cấu hình bộ lọc thẻ giả lập hiện tại ('raw' hoặc 'duplicate')."""
    return {
        "mode": mock_service.filter_mode,
        "absence_timeout_ms": mock_service.absence_timeout_ms,
        "mock": True
    }


@router.post("/filter")
@router.post("/api/filter")
@router.post("/api/v1/controls/filter")
async def set_filter_config(config: FilterConfigSchema):
    """Cấu hình chế độ bộ lọc thẻ giả lập ('raw' hoặc 'duplicate')."""
    mode_clean = config.mode.lower()
    if mode_clean not in ("raw", "duplicate", "dedup", "filter"):
        raise HTTPException(400, "invalid filter mode. Chỉ hỗ trợ 'raw' hoặc 'duplicate'")
    return await mock_service.set_filter(mode_clean, config.absence_timeout_ms)


