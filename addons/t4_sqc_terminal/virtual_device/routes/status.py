"""Status route for virtual RFID device."""
from fastapi import APIRouter
from virtual_device.mock_service import mock_service

router = APIRouter(tags=["1. Status"])


@router.get("/status")
@router.get("/api/status")
async def get_status():
    """Lấy trạng thái giả lập hiện tại của đầu đọc RFID."""
    return {
        "connected": mock_service.connected,
        "mode": mock_service.mode,
        "inventory_running": mock_service.inventory_running,
        "buzzer": mock_service.buzzer,
        "power_dbm": mock_service.power_dbm,
        "device_path": mock_service.device_path
    }
