#ifndef LIBRFID_READER_CONTEXT_H
#define LIBRFID_READER_CONTEXT_H

#include "librfid_api.h"
#include "rfid_filter.h"
#include <pthread.h>

struct librfid_api_reader {
    int fd;
    char device_path[64];
    pthread_mutex_t lock;
    uint8_t work_mode;
    bool buzzer_enabled;
    uint8_t power_dbm;
    struct rfid_filter_context filter_ctx;
};



#endif
