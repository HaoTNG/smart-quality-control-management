"""Mock Service managing state for virtual RFID reader device."""
import asyncio
import random
from datetime import datetime, timezone
from fastapi import HTTPException


from app.core.filters import create_tag_filter, BaseTagFilter


class MockRFIDService:
    def __init__(self):
        self.connected = True
        self.mode = "answer"
        self.inventory_running = False
        self.buzzer = False
        self.power_dbm = 15
        self.device_path = "/dev/hidraw_virtual0"
        self.filter_mode = "raw"
        self.absence_timeout_ms = 1500
        self.filter_instance: BaseTagFilter = create_tag_filter(self.filter_mode, self.absence_timeout_ms)
        
        # Ngân hàng bộ nhớ thẻ RFID giả lập
        self.virtual_tag = {
            "epc": "E280689400005028A01228BB",
            "tid": "E28011052000010203040506",
            "user": "000000000000000000000000"
        }
        
        # Danh sách kết nối WebSocket
        self.clients = set()
        self.stream_task = None

    async def set_filter(self, mode: str, absence_timeout_ms: int = 1500) -> dict:
        """Thay đổi chế độ bộ lọc thẻ cho Virtual Device."""
        self.filter_mode = mode.lower()
        self.absence_timeout_ms = absence_timeout_ms
        self.filter_instance = create_tag_filter(self.filter_mode, self.absence_timeout_ms)
        self.filter_instance.reset()
        return {
            "ok": True,
            "mode": self.filter_mode,
            "absence_timeout_ms": self.absence_timeout_ms,
            "mock": True
        }

    async def scan_one_shot(self, timeout_ms: int = 8000) -> dict:
        """Mô phỏng quét 1 lần (one-shot) trả về cả EPC và TID cho Virtual Device."""
        if not self.connected:
            raise HTTPException(503, detail="Không kết nối được đầu đọc RFID phần cứng.")
        
        # Dừng inventory nếu đang quét liên tục
        self.inventory_running = False

        now_iso = datetime.now(timezone.utc).isoformat()
        return {
            "ok": True,
            "epc": self.virtual_tag["epc"],
            "tid": self.virtual_tag["tid"],
            "antenna": 1,
            "rssi_raw": -52,
            "at": now_iso
        }

    async def start_stream_loop(self):
        """Vòng lặp phát sinh sự kiện thẻ giả lập khi ở trạng thái Quét liên tục."""
        mock_epcs = [
            "E280689400005028A01228BB",
            "E28011052000010203040507",
            "E28011052000010203040508",
            "E2806995000050187987763A"
        ]
        while True:
            await asyncio.sleep(0.3)
            if self.connected and self.inventory_running and self.clients:
                epc_choice = random.choice(mock_epcs)
                if self.filter_instance.should_emit(epc_choice):
                    rssi = random.randint(25, 45)
                    antenna = random.randint(1, 2)
                    now_str = datetime.now().strftime("%H:%M:%S")
                    
                    msg = {
                        "type": "tag",
                        "at": now_str,
                        "epc": epc_choice,
                        "antenna": antenna,
                        "rssi_raw": rssi,
                        "device_path": self.device_path
                    }
                    
                    # BroadCast sự kiện tới tất cả WebSocket clients
                    disconnected_clients = set()
                    for ws in list(self.clients):
                        try:
                            await ws.send_json(msg)
                        except Exception:
                            disconnected_clients.add(ws)
                
                self.clients -= disconnected_clients


mock_service = MockRFIDService()
