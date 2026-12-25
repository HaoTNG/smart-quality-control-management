"""Status API router."""
from fastapi import APIRouter
from app.core.service import service

router = APIRouter(tags=["1. Status"])


@router.get("/status")
@router.get("/api/status")
async def get_status():
    """Lấy trạng thái hiện tại của đầu đọc RFID và phần cứng."""
    return {
        "connected": bool(service.handle.value),
        "mode": service.mode,
        "inventory_running": service.inventory,
        "buzzer": service.buzzer,
        "power_dbm": service.power_dbm
    }
