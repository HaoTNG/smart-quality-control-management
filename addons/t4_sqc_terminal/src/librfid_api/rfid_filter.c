#define _POSIX_C_SOURCE 200809L
#include "rfid_filter.h"
#include <string.h>
#include <time.h>

/*
 * =====================================================================================
 * MODULE BỘ LỌC RFID CHUYÊN BIỆT
 * File: src/librfid_api/rfid_filter.c
 * 
 * Mô tả: Triển khai thuật toán Khử trùng EPC (De-duplication) với bộ đệm Cache LRU
 * và mốc thời gian chính xác millisecond (CLOCK_MONOTONIC).
 * =====================================================================================
 */

static uint64_t get_time_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)ts.tv_nsec / 1000000ULL;
}

void rfid_filter_init(struct rfid_filter_context *ctx, uint32_t debounce_ms) {
    if (!ctx) return;
    memset(ctx, 0, sizeof(*ctx));
    ctx->debounce_ms = debounce_ms;
}

void rfid_filter_set_debounce(struct rfid_filter_context *ctx, uint32_t debounce_ms) {
    if (!ctx) return;
    ctx->debounce_ms = debounce_ms;
}

bool rfid_de_duplication(struct rfid_filter_context *ctx,
                         const uint8_t *epc,
                         size_t epc_len) {
    if (!ctx || !epc || epc_len == 0) return false;

    // Nếu debounce_ms == 0, chức năng lọc trùng bị TẮT -> Luôn cho phép bắn event (false)
    if (ctx->debounce_ms == 0) return false;

    uint64_t now_ms = get_time_ms();

    // 1. Tìm xem EPC này đã tồn tại trong bộ đệm cache chưa
    for (size_t i = 0; i < ctx->cache_count; i++) {
        struct rfid_epc_cache_entry *entry = &ctx->cache[i];
        if (entry->epc_len == epc_len && memcmp(entry->epc, epc, epc_len) == 0) {
            uint64_t diff_ms = now_ms - entry->last_seen_ms;
            
            // Nếu khoảng thời gian từ lần cuối nhìn thấy < debounce_ms -> Thẻ TRÙNG -> Lọc bỏ (true)
            if (diff_ms < (uint64_t)ctx->debounce_ms) {
                entry->last_seen_ms = now_ms; // Cập nhật mốc thời gian mới nhất
                return true; // LOẠI BỎ (DUPLICATE)
            } else {
                // Đã vượt quá thời gian debounce_ms -> Coi là lượt đọc hợp lệ mới -> Bắn event (false)
                entry->last_seen_ms = now_ms;
                return false; // HỢP LỆ (ALLOW)
            }
        }
    }

    // 2. Chưa có trong cache -> Thêm mới vào cache
    if (ctx->cache_count < RFID_MAX_CACHE_ENTRIES) {
        size_t idx = ctx->cache_count++;
        memcpy(ctx->cache[idx].epc, epc, epc_len);
        ctx->cache[idx].epc_len = epc_len;
        ctx->cache[idx].last_seen_ms = now_ms;
    } else {
        // Nếu cache đầy (64 thẻ), thay thế phần tử cũ nhất (LRU replacement)
        size_t oldest_idx = 0;
        uint64_t oldest_time = ctx->cache[0].last_seen_ms;
        for (size_t i = 1; i < RFID_MAX_CACHE_ENTRIES; i++) {
            if (ctx->cache[i].last_seen_ms < oldest_time) {
                oldest_time = ctx->cache[i].last_seen_ms;
                oldest_idx = i;
            }
        }
        memcpy(ctx->cache[oldest_idx].epc, epc, epc_len);
        ctx->cache[oldest_idx].epc_len = epc_len;
        ctx->cache[oldest_idx].last_seen_ms = now_ms;
    }

    return false; // THẺ MỚI -> HỢP LỆ (ALLOW)
}
