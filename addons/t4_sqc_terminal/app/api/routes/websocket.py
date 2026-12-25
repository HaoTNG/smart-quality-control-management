"""WebSocket streaming router."""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.core.service import service

router = APIRouter(tags=["WebSocket Stream"])


@router.websocket("/ws/tags")
async def websocket_tags_endpoint(ws: WebSocket):
    """WebSocket endpoint đẩy event EPC đọc thẻ theo thời gian thực."""
    await ws.accept()
    service.clients.add(ws)
    await ws.send_json({
        "type": "state",
        "connected": bool(service.handle.value),
        "inventory_running": service.inventory
    })
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        service.clients.discard(ws)
