CC ?= gcc
CFLAGS ?= -std=c11 -O2 -Wall -Wextra -Wpedantic

BUILD_DIR := build
LIBRARY := $(BUILD_DIR)/librfid_api.so
C_SOURCES := src/librfid_api/librfid_api.c src/librfid_api/rfid_transport.c src/librfid_api/rfid_readwrite.c src/librfid_api/rfid_stream_mode.c src/librfid_api/librfid_webmin.c src/librfid_api/rfid_filter.c
C_HEADERS := src/librfid_api/librfid_api.h src/librfid_api/reader_context.h src/librfid_api/rfid_transport.h src/librfid_api/rfid_readwrite.h src/librfid_api/rfid_stream_mode.h src/librfid_api/librfid_webmin.h src/librfid_api/rfid_filter.h


.PHONY: all library clean

all: library

library: $(LIBRARY)

$(LIBRARY): $(C_SOURCES) $(C_HEADERS)
	mkdir -p $(BUILD_DIR)
	$(CC) $(CFLAGS) -fPIC -shared -pthread -o $@ $(C_SOURCES)

clean:
	rm -rf $(BUILD_DIR)
