#ifndef LIBRFID_READWRITE_H
#define LIBRFID_READWRITE_H

#include "librfid_api.h"

int librfid_api_read(struct librfid_api_reader *reader,
                     const struct librfid_api_read_request *request,
                     struct librfid_api_read_response *response,
                     int timeout_ms);
int librfid_api_write(struct librfid_api_reader *reader,
                      const struct librfid_api_write_request *request,
                      struct librfid_api_write_response *response,
                      int timeout_ms);

#endif
