#ifndef LIBRFID_TRANSPORT_H
#define LIBRFID_TRANSPORT_H

#include "librfid_api.h"

#define RFID_HID_REPORT 64
#define RFID_FRAME_MAX 63

struct librfid_webmin_device_id;

int rfid_transport_open(char *device_path, size_t path_size);
int rfid_transport_open_with_whitelist(const struct librfid_webmin_device_id *allowed_list,
                                        size_t allowed_count,
                                        char *device_path,
                                        size_t path_size);


int rfid_transport_send(int fd, uint8_t command, const uint8_t *payload,
                        size_t payload_length, uint8_t *reply,
                        size_t reply_capacity, int timeout_ms);
                        
int rfid_transport_wait(int fd, uint8_t command, uint8_t *reply,
                        size_t reply_capacity, int timeout_ms);

#endif
