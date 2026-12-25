"""ReaderService Singleton managing reader lifecycle, mutex locks, and streaming."""
import asyncio
import ctypes
import time
from datetime import datetime, timezone
from fastapi import WebSocket, HTTPException

from app.core.config import READER_NOT_FOUND, TRANSPORT_FAILED, TIMEOUT
from app.core.ffi_bindings import load_librfid_c_library, TagEvent, ReadRequest, ReadResponse
from app.core.filters import create_tag_filter, BaseTagFilter


class ReaderService:
    """One process-wide handle. Thread-safe execution via asyncio.Lock."""
    def __init__(self):
        self.lib = load_librfid_c_library()
        self.handle = ctypes.c_void_p()
        self.lock = asyncio.Lock()
        self.mode = "answer"
        self.inventory = False
        self.buzzer = False
        self.power_dbm = 15
        self.filter_mode = "raw"
        self.absence_timeout_ms = 1500
        self.filter_instance: BaseTagFilter = create_tag_filter(self.filter_mode, self.absence_timeout_ms)
        self.clients: set[WebSocket] = set()
        self.retry_task = None
        self.stream_task = None

    def name(self, code: int) -> str:
        """Trả về chuỗi thông báo mã trạng thái từ C ABI."""
        return self.lib.librfid_api_status_name(code).decode()

    async def connect_once(self) -> bool:
        """Thử kết nối 1 lần với đầu đọc mặc định."""
        async with self.lock:
            if self.handle.value:
                return True
            handle = ctypes.c_void_p()
            code = await asyncio.to_thread(self.lib.librfid_api_open, ctypes.byref(handle))
            if code == 0:
                self.handle = handle
                self.mode = "answer"
                self.buzzer = False
                self.power_dbm = 15
                return True
            return False

    async def disconnect(self):
        """Đóng kết nối với đầu đọc hiện tại."""
        async with self.lock:
            if self.handle.value:
                await asyncio.to_thread(self.lib.librfid_api_close, self.handle)
            self.handle = ctypes.c_void_p()
            self.inventory = False
            self.buzzer = False

    async def retry_loop(self):
        """Vòng lặp tự động kết nối lại mỗi 4 giây nếu mất kết nối."""
        while True:
            if not self.handle.value:
                await self.connect_once()
            await asyncio.sleep(4)

    async def call(self, function, *args):
        """Gọi hàm C thread-safe có tự động đóng handle nếu gặp lỗi phần cứng nặng."""
        async with self.lock:
            if not self.handle.value:
                return READER_NOT_FOUND
            code = await asyncio.to_thread(function, self.handle, *args)
            if code in (READER_NOT_FOUND, TRANSPORT_FAILED):
                self.lib.librfid_api_close(self.handle)
                self.handle = ctypes.c_void_p()
                self.inventory = False
                self.buzzer = False
            return code

    async def broadcast(self, payload: dict):
        """Phát dữ liệu JSON tới tất cả các kết nối WebSocket client."""
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                self.clients.discard(ws)

    async def set_filter(self, mode: str, absence_timeout_ms: int = 1500) -> dict:
        """Thay đổi chế độ bộ lọc thẻ (raw vs duplicate presence)."""
        async with self.lock:
            self.filter_mode = mode.lower()
            self.absence_timeout_ms = absence_timeout_ms
            self.filter_instance = create_tag_filter(self.filter_mode, self.absence_timeout_ms)
            self.filter_instance.reset()
            return {
                "ok": True,
                "mode": self.filter_mode,
                "absence_timeout_ms": self.absence_timeout_ms
            }

    async def stream_loop(self):
        """Vòng lặp đọc sự kiện thẻ 0x45 và phát qua WebSocket qua bộ lọc filter_instance."""
        while True:
            if not self.inventory or not self.handle.value:
                await asyncio.sleep(0.15)
                continue
            event = TagEvent()
            code = await self.call(self.lib.librfid_api_next_tag_event, ctypes.byref(event), 500)
            if code == 0 and event.epc_length <= 48:
                epc_hex = bytes(event.epc[:event.epc_length]).hex().upper()
                if self.filter_instance.should_emit(epc_hex):
                    await self.broadcast({
                        "type": "tag",
                        "at": time.strftime("%H:%M:%S"),
                        "epc": epc_hex,
                        "antenna": event.antenna,
                        "rssi_raw": event.rssi_raw
                    })
            elif code not in (0, TIMEOUT):
                await self.broadcast({"type": "stream_error", "error": self.name(code)})

    async def scan_one_shot(self, timeout_ms: int = 8000) -> dict:
        """Thực hiện quét 1 lần (one-shot) trả về cả EPC và TID trong cùng 1 response."""
        async with self.lock:
            if not self.handle.value:
                raise HTTPException(503, detail="Không kết nối được đầu đọc RFID phần cứng.")

            start_time = time.time()
            timeout_sec = max(1.0, timeout_ms / 1000.0)

            # Dừng inventory cũ nếu đang phát
            if self.inventory:
                await asyncio.to_thread(self.lib.librfid_api_stop_inventory, self.handle, 1500)
                self.inventory = False

            # Bật ActiveMode nếu chưa bật
            if self.mode != "active":
                code = await asyncio.to_thread(self.lib.librfid_api_set_work_mode, self.handle, 1, 1500)
                if code == 0:
                    self.mode = "active"

            # Kích hoạt inventory
            code = await asyncio.to_thread(self.lib.librfid_api_start_inventory, self.handle, 1500)
            if code != 0:
                raise HTTPException(503, detail="Không kết nối được đầu đọc RFID phần cứng.")
            self.inventory = True

            best_event = None
            try:
                while (time.time() - start_time) < timeout_sec:
                    event = TagEvent()
                    res_code = await asyncio.to_thread(self.lib.librfid_api_next_tag_event, self.handle, ctypes.byref(event), 300)
                    if res_code == 0 and event.epc_length <= 48:
                        if best_event is None or event.rssi_raw > best_event.rssi_raw:
                            best_event = TagEvent()
                            ctypes.memmove(ctypes.byref(best_event), ctypes.byref(event), ctypes.sizeof(TagEvent))
                            break
                    elif res_code in (READER_NOT_FOUND, TRANSPORT_FAILED):
                        self.lib.librfid_api_close(self.handle)
                        self.handle = ctypes.c_void_p()
                        raise HTTPException(503, detail="Không kết nối được đầu đọc RFID phần cứng.")
                    await asyncio.sleep(0.05)
            finally:
                # Luôn luôn dừng inventory sau khi kết thúc scan
                await asyncio.to_thread(self.lib.librfid_api_stop_inventory, self.handle, 1500)
                self.inventory = False

            if not best_event:
                raise HTTPException(408, detail="Không phát hiện RFID trong thời gian chờ.")

            epc_hex = bytes(best_event.epc[:best_event.epc_length]).hex().upper()

            # Đọc Memory Bank TID (Bank 2, Pointer 0, 6 Words = 12 Bytes)
            read_req = ReadRequest(2, 0, 6, (ctypes.c_uint8 * 4)(0, 0, 0, 0))
            read_resp = ReadResponse()
            read_code = await asyncio.to_thread(self.lib.librfid_api_read, self.handle, ctypes.byref(read_req), ctypes.byref(read_resp), 2000)
            if read_code == 0 and read_resp.data_length > 0:
                tid_hex = bytes(read_resp.data[:read_resp.data_length]).hex().upper()
            else:
                tid_hex = epc_hex

            now_iso = datetime.now(timezone.utc).isoformat()
            return {
                "ok": True,
                "epc": epc_hex,
                "tid": tid_hex,
                "antenna": int(best_event.antenna),
                "rssi_raw": int(best_event.rssi_raw),
                "at": now_iso
            }


# Instantiation Singleton
service = ReaderService()
