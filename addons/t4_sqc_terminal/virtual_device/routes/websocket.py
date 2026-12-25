"""WebSocket stream route for virtual RFID device."""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from virtual_device.mock_service import mock_service

router = APIRouter(tags=["5. WebSocket Real-time Stream"])


@router.websocket("/ws/tags")
async def websocket_tags_endpoint(ws: WebSocket):
    """WebSocket endpoint đẩy event EPC thẻ RFID giả lập theo thời gian thực."""
    await ws.accept()
    mock_service.clients.add(ws)
    await ws.send_json({
        "type": "state",
        "connected": mock_service.connected,
        "inventory_running": mock_service.inventory_running,
        "mock": True
    })
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        mock_service.clients.discard(ws)
