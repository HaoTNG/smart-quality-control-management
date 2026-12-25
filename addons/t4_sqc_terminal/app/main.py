"""FastAPI Pure Hardware API Gateway entrypoint for UHF RFID Reader and Webmin API."""
import asyncio
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.core.service import service
from app.api.router import api_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Vòng đời API Gateway: Tự động khởi tạo kết nối C context khi startup và đóng khi shutdown."""
    await service.connect_once()
    service.retry_task = asyncio.create_task(service.retry_loop())
    service.stream_task = asyncio.create_task(service.stream_loop())
    yield
    for task in (service.retry_task, service.stream_task):
        if task:
            task.cancel()
    for task in (service.retry_task, service.stream_task):
        if task:
            with contextlib.suppress(asyncio.CancelledError):
                await task
    await service.disconnect()


# Khởi tạo Pure Hardware API Gateway Server (Không chứa giao diện UI ứng dụng)
app = FastAPI(
    title="UHF RFID Hardware API Gateway",
    description="Hệ thống Pure REST & WebSocket API Gateway chuẩn hóa cho đầu đọc UHF RFID Linux (Dành cho Backend & Frontend Team tích hợp)",
    version="1.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# Gắn toàn bộ mô-đun API routers vào Gateway
app.include_router(api_router)


# Route phụ dành riêng cho Demo / Mô phỏng Client calling API
@app.get("/demo", tags=["Client Simulator Demo"], include_in_schema=False)
async def client_simulator_demo():
    """Route phục vụ Trình mô phỏng Client Demo (app/client_simulator/index.html)."""
    simulator_path = Path(__file__).resolve().parent / "client_simulator" / "index.html"
    return FileResponse(simulator_path)
