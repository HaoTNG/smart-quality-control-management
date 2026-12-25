/*
 * Module Bộ lọc RFID Chuyên biệt (librfid_filter.h)
 * Quản lý các thuật toán lọc phần cứng (Lọc trùng EPC, Lọc RSSI, Lọc Prefix,...)
 */
#ifndef LIBRFID_FILTER_H
#define LIBRFID_FILTER_H

#include "librfid_api.h"
#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define RFID_MAX_CACHE_ENTRIES 64

/**
 * Struct chứa thông tin 1 thẻ RFID trong bộ đệm cache khử trùng
 */
struct rfid_epc_cache_entry {
    uint8_t epc[LIBRFID_API_MAX_EPC]; // Chuỗi byte EPC
    size_t epc_len;                    // Độ dài EPC
    uint64_t last_seen_ms;             // Mốc thời gian lần cuối phát hiện thẻ (ms)
};

/**
 * Struct Context quản lý tất cả các bộ lọc cho một Reader
 */
struct rfid_filter_context {
    struct rfid_epc_cache_entry cache[RFID_MAX_CACHE_ENTRIES]; // Bộ đệm cache thẻ
    size_t cache_count;                                        // Số lượng thẻ hiện trong cache
    uint32_t debounce_ms;                                      // Thời gian lọc trùng (0 = tắt lọc)
};

/**
 * Khởi tạo Context bộ lọc với thời gian debounce mặc định (ms)
 */
void rfid_filter_init(struct rfid_filter_context *ctx, uint32_t debounce_ms);

/**
 * Cập nhật thời gian lọc trùng EPC debounce (ms)
 */
void rfid_filter_set_debounce(struct rfid_filter_context *ctx, uint32_t debounce_ms);

/**
 * Thuật toán Khử trùng EPC (De-duplication).
 * 
 * @param ctx     Con trỏ tới rfid_filter_context của reader
 * @param epc     Mảng byte EPC phát hiện
 * @param epc_len Độ dài EPC
 * @return true nếu thẻ bị trùng trong khoảng debounce_ms (cần LỌC BỎ).
 *         false nếu là thẻ mới / thẻ hợp lệ (cho phép BẮN EVENT).
 */
bool rfid_de_duplication(struct rfid_filter_context *ctx,
                         const uint8_t *epc,
                         size_t epc_len);

#ifdef __cplusplus
}
#endif

#endif /* LIBRFID_FILTER_H */
