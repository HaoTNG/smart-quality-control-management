"""Tag Filter Strategy Module for UHF RFID Reader API Gateway.

Quản lý các chiến lược lọc thẻ ở tầng Python (Strategy Pattern):
1. RawFilter: Mode 'raw' - Không lọc gì cả, phát toàn bộ event 0x45 thô.
2. DuplicatePresenceFilter: Mode 'duplicate' - Lọc trùng thông minh theo hiện diện/vắng bóng.
"""
import time
from typing import Dict


class BaseTagFilter:
    """Interface cơ sở cho các thuật toán lọc thẻ RFID."""

    def should_emit(self, epc: str) -> bool:
        """Xác định sự kiện thẻ epc có hợp lệ để phát đi hay không (True: Cho phép, False: Lọc bỏ)."""
        raise NotImplementedError

    def reset(self):
        """Xóa sạch bộ đệm cache trạng thái của filter."""
        pass


class RawFilter(BaseTagFilter):
    """Mode 'raw': Tắt toàn bộ bộ lọc, phát 100% sự kiện thẻ đọc được."""

    def should_emit(self, epc: str) -> bool:
        return True

    def reset(self):
        pass


class DuplicatePresenceFilter(BaseTagFilter):
    """Mode 'duplicate': Lọc trùng theo cơ chế Nhấc thẻ ra (Presence / Absence Tracking).

    - Lần đầu quẹt -> Cho phép phát (True).
    - Đặt thẻ liên tục trên anten -> Chặn (False), đồng thời duy trì mốc thời gian nhìn thấy cuối.
    - Nhấc thẻ ra quá khoảng absence_timeout_ms -> Chuyển về trạng thái Vắng bóng.
    - Quẹt lại thẻ -> Phát nhận diện lượt quẹt mới (True).
    """

    def __init__(self, absence_timeout_ms: int = 1500):
        self.absence_timeout_ms = max(100, absence_timeout_ms)
        self.last_seen_map: Dict[str, float] = {}

    def should_emit(self, epc: str) -> bool:
        now_ms = time.time() * 1000.0
        last_seen = self.last_seen_map.get(epc, 0.0)
        elapsed = now_ms - last_seen

        if elapsed > self.absence_timeout_ms:
            # Thẻ chưa từng xuất hiện HOẶC đã được nhấc ra khỏi anten quá khoảng absence_timeout_ms
            self.last_seen_map[epc] = now_ms
            return True  # Nhận diện lượt quẹt thẻ mới -> CHO PHÉP BẮN EVENT
        else:
            # Thẻ vẫn đang nằm liên tục trong vùng đọc anten -> Cập nhật mốc thời gian và lọc bỏ
            self.last_seen_map[epc] = now_ms
            return False  # LỌC BỎ (DUPLICATE)

    def reset(self):
        """Xóa toàn bộ cache lịch sử quẹt thẻ."""
        self.last_seen_map.clear()


def create_tag_filter(mode: str = "raw", absence_timeout_ms: int = 1500) -> BaseTagFilter:
    """Hàm Factory tạo instance Filter dựa trên mode cấu hình."""
    mode_clean = str(mode).strip().lower()
    if mode_clean in ("duplicate", "dedup", "filter"):
        return DuplicatePresenceFilter(absence_timeout_ms=absence_timeout_ms)
    # Mặc định chọn RawFilter
    return RawFilter()
