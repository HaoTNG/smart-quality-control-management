"""Virtual Hardware RFID Device API Gateway Entrypoint.

Khởi chạy server giả lập thiết bị (không cần cắm phần cứng thật và không cần sudo):
    uvicorn virtual_device.main:app --host 0.0.0.0 --port 8091
"""
import asyncio
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from virtual_device.mock_service import mock_service
from virtual_device.routes import status, controls, readwrite, webmin, websocket


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Vòng đời Virtual Device Gateway: Tự động chạy background mock stream loop."""
    mock_service.stream_task = asyncio.create_task(mock_service.start_stream_loop())
    yield
    if mock_service.stream_task:
        mock_service.stream_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await mock_service.stream_task


# Khởi tạo Virtual Device Gateway FastAPI App
app = FastAPI(
    title="UHF RFID Virtual Device Hardware Gateway (Mock Simulator)",
    description="Hệ thống REST & WebSocket API Gateway Giả lập Phần cứng UHF RFID Reader (Dành cho Devs test mà không cần phần cứng thật)",
    version="1.0.0-mock",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# Gắn toàn bộ routers
app.include_router(status.router)
app.include_router(controls.router)
app.include_router(readwrite.router)
app.include_router(webmin.router)
app.include_router(websocket.router)


@app.get("/demo", tags=["Client Simulator Demo"], include_in_schema=False)
async def client_simulator_demo():
    """Route phục vụ Trình mô phỏng Client Demo cho Virtual Device."""
    simulator_path = Path(__file__).resolve().parent / "client_simulator" / "index.html"
    return FileResponse(simulator_path)
