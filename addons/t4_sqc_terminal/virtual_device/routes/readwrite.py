"""Memory read and write route for virtual RFID device."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from virtual_device.mock_service import mock_service

router = APIRouter(tags=["3. Memory Read/Write"])

BANKS = {"tid": (2, 0), "epc": (1, 2), "user": (3, 0)}


class ReadBody(BaseModel):
    words: int = Field(default=6, ge=1, le=27, description="Số lượng words cần đọc (1 word = 2 bytes)")
    word_pointer: int | None = Field(default=None, ge=0, le=255, description="Vị trí word pointer bắt đầu")


class WriteBody(BaseModel):
    hex_data: str = Field(..., description="Chuỗi Hex data cần ghi vào thẻ (ví dụ: 'E2806995000050187987763A')")
    word_pointer: int | None = Field(default=None, ge=0, le=255, description="Vị trí word pointer bắt đầu ghi (Mặc định: EPC=2, User=0)")
    access_password: str = Field(default="00000000", description="Mật khẩu truy cập Access Password 4 bytes hex (mặc định 00000000)")


@router.get("/read/{bank}")
@router.post("/read/{bank}")
@router.post("/api/read/{bank}")
async def read_memory_bank(bank: str, words: int = 6, word_pointer: int | None = None, body: ReadBody | None = None):
    """Mô phỏng đọc dữ liệu 1 lần từ Memory Bank Gen2 (tid, epc, user)."""
    bank_lower = bank.lower()
    if bank_lower not in BANKS:
        raise HTTPException(404, f"Unknown memory bank '{bank}'. Chỉ hỗ trợ: tid, epc, user")
    if mock_service.inventory_running:
        raise HTTPException(409, "Cần dừng quét liên tục (stop inventory) trước khi đọc memory bank.")

    effective_words = body.words if body else words
    effective_ptr = body.word_pointer if (body and body.word_pointer is not None) else word_pointer

    # Lấy dữ liệu hex từ bộ nhớ thẻ ảo
    hex_full = mock_service.virtual_tag.get(bank_lower, "000000000000")
    byte_count = effective_words * 2
    
    # Slice dữ liệu hex mô phỏng
    hex_data = hex_full[:byte_count * 2].upper()
    if len(hex_data) < byte_count * 2:
        hex_data = hex_data.ljust(byte_count * 2, '0')

    return {
        "bank": bank_lower,
        "hex": hex_data,
        "bytes": len(hex_data) // 2,
        "reader_status": "0x01",
        "mock": True
    }


@router.post("/write/{bank}")
@router.post("/api/write/{bank}")
async def write_memory_bank(bank: str, body: WriteBody):
    """Mô phỏng ghi dữ liệu Hex vào Memory Bank Gen2 (hỗ trợ: epc, user)."""
    bank_lower = bank.lower()
    if bank_lower not in BANKS:
        raise HTTPException(404, f"Unknown memory bank '{bank}'. Chỉ hỗ trợ: epc, user")
    if bank_lower == "tid":
        raise HTTPException(400, "Memory bank TID là vùng nhớ Read-Only của chip, không thể ghi.")
    if mock_service.inventory_running:
        raise HTTPException(409, "Cần dừng quét liên tục (stop inventory) trước khi ghi memory bank.")

    # Làm sạch chuỗi Hex data
    hex_clean = (body.hex_data.replace("0x", "")
                 .replace("0X", "")
                 .replace(",", "")
                 .replace(" ", "")
                 .replace("\n", "")
                 .replace("\r", "")
                 .replace("\t", ""))
    try:
        raw_bytes = bytes.fromhex(hex_clean)
    except ValueError:
        raise HTTPException(400, f"Chuỗi Hex data không hợp lệ: '{body.hex_data}'")

    if len(raw_bytes) == 0:
        raise HTTPException(400, "Dữ liệu hex ghi không được để rỗng.")
    if len(raw_bytes) % 2 != 0:
        raise HTTPException(400, f"Độ dài dữ liệu hex ({len(raw_bytes)} bytes) phải là số chẵn (1 word = 2 bytes).")

    words = len(raw_bytes) // 2
    if words > 24:
        raise HTTPException(400, f"Dữ liệu quá dài ({words} words / {len(raw_bytes)} bytes). Giới hạn tối đa 24 words (48 bytes).")

    # Cập nhật bộ nhớ ảo
    written_hex = raw_bytes.hex().upper()
    mock_service.virtual_tag[bank_lower] = written_hex

    bank_id, default_ptr = BANKS[bank_lower]
    effective_ptr = body.word_pointer if body.word_pointer is not None else default_ptr

    return {
        "bank": bank_lower,
        "written_hex": written_hex,
        "bytes_written": len(raw_bytes),
        "words_written": words,
        "word_pointer": effective_ptr,
        "reader_status": "0x01",
        "mock": True
    }
