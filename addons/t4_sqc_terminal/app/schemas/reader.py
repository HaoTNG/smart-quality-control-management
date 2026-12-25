"""Pydantic schemas for memory read and status endpoints."""
from pydantic import BaseModel, Field


class ReadBody(BaseModel):
    words: int = Field(default=6, ge=1, le=27, description="Số lượng words cần đọc (1 word = 2 bytes)")
    word_pointer: int | None = Field(default=None, ge=0, le=255, description="Vị trí word pointer bắt đầu")


class WriteBody(BaseModel):
    hex_data: str = Field(..., description="Chuỗi Hex data cần ghi vào thẻ (ví dụ: 'E2806995000050187987763A')")
    word_pointer: int | None = Field(default=None, ge=0, le=255, description="Vị trí word pointer bắt đầu ghi (Mặc định: EPC=2, User=0)")
    access_password: str = Field(default="00000000", description="Mật khẩu truy cập Access Password 4 bytes hex (mặc định 00000000)")


class StatusResponse(BaseModel):
    connected: bool
    mode: str
    inventory_running: bool
    buzzer: bool
    power_dbm: int


class FilterConfigSchema(BaseModel):
    mode: str = Field(default="raw", description="Chế độ bộ lọc thẻ: 'raw' (tắt lọc) hoặc 'duplicate' (lọc trùng nhấc thẻ)")
    absence_timeout_ms: int = Field(default=1500, ge=100, le=60000, description="Thời gian nhấc thẻ (ms) trong chế độ duplicate")

