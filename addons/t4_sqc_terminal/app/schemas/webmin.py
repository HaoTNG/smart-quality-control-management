"""Pydantic schemas for Webmin Hardware Management endpoints."""
from pydantic import BaseModel, Field


class WhitelistItem(BaseModel):
    hex_id: str = Field(..., description="Chuỗi Hex ID của thiết bị (VD: 0600FF0901A1...)")
    name: str = Field(default="RFID Reader", description="Tên gợi nhớ cho thiết bị")


class WebminConnectBody(BaseModel):
    whitelist: list[WhitelistItem] = Field(..., description="Danh sách Whitelist ID KTV phê duyệt")


class WebminConnectResult(BaseModel):
    status_code: int
    status_name: str
    message: str
    connected_path: str
    matched_id_hex: str
    connected: bool
