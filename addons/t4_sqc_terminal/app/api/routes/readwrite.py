"""Direct memory bank read/write API router."""
import ctypes
from fastapi import APIRouter, HTTPException
from app.core.service import service
from app.core.ffi_bindings import ReadRequest, ReadResponse, WriteRequest, WriteResponse
from app.schemas.reader import ReadBody, WriteBody

router = APIRouter(tags=["3. Memory Read/Write"])

BANKS = {"tid": (2, 0), "epc": (1, 2), "user": (3, 0)}


def check_result(code: int):
    if code:
        raise HTTPException(503 if code in (2, 4) else 422, {"error": service.name(code), "code": code})


@router.get("/read/{bank}")
@router.post("/read/{bank}")
@router.post("/api/read/{bank}")
async def read_memory_bank(bank: str, words: int = 6, word_pointer: int | None = None, body: ReadBody | None = None):
    """Đọc 1 lần dữ liệu từ Memory Bank Gen2 (tid, epc, user). Hỗ trợ cả GET mở trực tiếp URL trình duyệt và POST."""
    bank_lower = bank.lower()
    if bank_lower not in BANKS:
        raise HTTPException(404, f"Unknown memory bank '{bank}'. Chỉ hỗ trợ: tid, epc, user")
    if service.inventory:
        raise HTTPException(409, "Cần dừng quét liên tục (stop inventory) trước khi đọc memory bank.")

    # Ưu tiên tham số từ body nếu có, nếu không lấy từ query params
    effective_words = body.words if body else words
    effective_ptr = body.word_pointer if (body and body.word_pointer is not None) else word_pointer

    bank_id, default_ptr = BANKS[bank_lower]
    response = ReadResponse()
    request = ReadRequest(
        bank_id,
        effective_ptr if effective_ptr is not None else default_ptr,
        effective_words,
        (ctypes.c_uint8 * 4)(0, 0, 0, 0)
    )

    code = await service.call(
        service.lib.librfid_api_read,
        ctypes.byref(request),
        ctypes.byref(response),
        3000
    )
    check_result(code)

    hex_data = bytes(response.data[:response.data_length]).hex().upper()
    return {
        "bank": bank_lower,
        "hex": hex_data,
        "bytes": response.data_length,
        "reader_status": f"0x{response.reader_status:02X}"
    }


@router.post("/write/{bank}")
@router.post("/api/write/{bank}")
async def write_memory_bank(bank: str, body: WriteBody):
    """Ghi dữ liệu Hex vào Memory Bank Gen2 (hỗ trợ bank: epc, user)."""
    bank_lower = bank.lower()
    if bank_lower not in BANKS:
        raise HTTPException(404, f"Unknown memory bank '{bank}'. Chỉ hỗ trợ: epc, user")
    if bank_lower == "tid":
        raise HTTPException(400, "Memory bank TID là vùng nhớ Read-Only của chip, không thể ghi.")
    if service.inventory:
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

    # Access password 4 bytes
    pwd_clean = (body.access_password.replace("0x", "").replace("0X", "").replace(" ", ""))
    try:
        pwd_bytes = bytes.fromhex(pwd_clean)
        if len(pwd_bytes) != 4:
            raise ValueError
    except ValueError:
        raise HTTPException(400, f"Access password phải là chuỗi Hex 4 bytes (8 ký tự), ví dụ: '00000000'")

    bank_id, default_ptr = BANKS[bank_lower]
    effective_ptr = body.word_pointer if body.word_pointer is not None else default_ptr

    request = WriteRequest()
    request.bank = bank_id
    request.word_pointer = effective_ptr
    request.words = words
    for i in range(4):
        request.access_password[i] = pwd_bytes[i]
    for i, b in enumerate(raw_bytes):
        request.data[i] = b
    request.data_length = len(raw_bytes)

    response = WriteResponse()

    code = await service.call(
        service.lib.librfid_api_write,
        ctypes.byref(request),
        ctypes.byref(response),
        3000
    )
    check_result(code)

    return {
        "bank": bank_lower,
        "written_hex": raw_bytes.hex().upper(),
        "bytes_written": len(raw_bytes),
        "words_written": words,
        "word_pointer": effective_ptr,
        "reader_status": f"0x{response.reader_status:02X}"
    }

