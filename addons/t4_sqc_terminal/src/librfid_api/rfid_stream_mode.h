#ifndef LIBRFID_STREAM_MODE_H
#define LIBRFID_STREAM_MODE_H

#include "librfid_api.h"

int librfid_api_set_work_mode(struct librfid_api_reader *reader, uint8_t mode, int timeout_ms);
int librfid_api_set_buzzer(struct librfid_api_reader *reader, bool enabled, int timeout_ms);
int librfid_api_set_power(struct librfid_api_reader *reader, uint8_t power_dbm, int timeout_ms);
int librfid_api_set_debounce(struct librfid_api_reader *reader, uint32_t debounce_ms);
int librfid_api_start_inventory(struct librfid_api_reader *reader, int timeout_ms);


int librfid_api_stop_inventory(struct librfid_api_reader *reader, int timeout_ms);
int librfid_api_next_tag_event(struct librfid_api_reader *reader,
                               struct librfid_api_tag_event *event, int timeout_ms);

#endif
