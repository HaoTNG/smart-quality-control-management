"""Webmin administration route for virtual RFID device."""
from typing import List
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from virtual_device.mock_service import mock_service

router = APIRouter(tags=["4. Webmin Admin"])


class WhitelistItem(BaseModel):
    hex_id: str = Field(..., description="Chuỗi Hex ID của thiết bị")
    name: str = Field(default="Virtual Reader", description="Tên thiết bị gán nhãn")


class WebminConnectBody(BaseModel):
    whitelist: List[WhitelistItem] = Field(..., description="Danh sách thiết bị Whitelist ID")


@router.post("/webmin/connect")
@router.post("/api/webmin/connect")
async def webmin_connect(body: WebminConnectBody):
    """Mô phỏng kết nối đầu đọc RFID ảo theo danh sách Whitelist ID."""
    if not body.whitelist:
        raise HTTPException(400, "Danh sách Whitelist ID không được để rỗng.")

    matched_item = body.whitelist[0]
    hex_clean = matched_item.hex_id.replace("0x", "").replace(" ", "").upper()

    mock_service.connected = True
    mock_service.mode = "answer"
    mock_service.inventory_running = False

    return {
        "status_code": 0,
        "status_name": "ok",
        "message": f"Kết nối thành công thiết bị giả lập '{matched_item.name}' tại cổng /dev/hidraw_virtual0.",
        "connected_path": mock_service.device_path,
        "matched_id_hex": hex_clean[:64],
        "connected": True,
        "mock": True
    }


@router.get("/webmin/power/{dbm}")
@router.post("/webmin/power/{dbm}")
@router.post("/api/webmin/power/{dbm}")
async def set_rf_power(dbm: int):
    """Điều chỉnh công suất phát Anten RF ảo (0 dBm .. 30 dBm)."""
    if dbm < 0 or dbm > 30:
        raise HTTPException(400, "Công suất dBm phải nằm trong khoảng từ 0 đến 30 dBm")
    mock_service.power_dbm = dbm
    return {
        "connected": mock_service.connected,
        "mode": mock_service.mode,
        "inventory_running": mock_service.inventory_running,
        "buzzer": mock_service.buzzer,
        "power_dbm": mock_service.power_dbm,
        "device_path": mock_service.device_path
    }
