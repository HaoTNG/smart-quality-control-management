"""Ctypes FFI Bindings for librfid_api.so dynamic library."""
import ctypes
from app.core.config import LIBRARY_PATH


class ReadRequest(ctypes.Structure):
    _fields_ = [
        ("bank", ctypes.c_uint8),
        ("word_pointer", ctypes.c_uint8),
        ("words", ctypes.c_uint8),
        ("access_password", ctypes.c_uint8 * 4)
    ]


class ReadResponse(ctypes.Structure):
    _fields_ = [
        ("reader_status", ctypes.c_uint8),
        ("data", ctypes.c_uint8 * 54),
        ("data_length", ctypes.c_size_t),
        ("device_path", ctypes.c_char * 64)
    ]


class WriteRequest(ctypes.Structure):
    _fields_ = [
        ("bank", ctypes.c_uint8),
        ("word_pointer", ctypes.c_uint8),
        ("words", ctypes.c_uint8),
        ("access_password", ctypes.c_uint8 * 4),
        ("data", ctypes.c_uint8 * 54),
        ("data_length", ctypes.c_size_t)
    ]


class WriteResponse(ctypes.Structure):
    _fields_ = [
        ("reader_status", ctypes.c_uint8),
        ("device_path", ctypes.c_char * 64)
    ]


class TagEvent(ctypes.Structure):
    _fields_ = [
        ("reader_serial", ctypes.c_uint8 * 7),
        ("tag_type", ctypes.c_uint8),
        ("antenna", ctypes.c_uint8),
        ("rssi_raw", ctypes.c_uint8),
        ("epc", ctypes.c_uint8 * 48),
        ("epc_length", ctypes.c_size_t),
        ("device_path", ctypes.c_char * 64)
    ]


class WebminDeviceId(ctypes.Structure):
    _fields_ = [
        ("id_bytes", ctypes.c_uint8 * 64),
        ("id_len", ctypes.c_size_t),
        ("name", ctypes.c_char * 32)
    ]


class WebminConnectRequest(ctypes.Structure):
    _fields_ = [
        ("allowed_list", ctypes.POINTER(WebminDeviceId)),
        ("allowed_count", ctypes.c_size_t),
        ("timeout_ms", ctypes.c_int)
    ]


class WebminConnectResponse(ctypes.Structure):
    _fields_ = [
        ("status_code", ctypes.c_int),
        ("connected_device_path", ctypes.c_char * 64),
        ("matched_id", ctypes.c_uint8 * 64),
        ("matched_id_len", ctypes.c_size_t),
        ("message", ctypes.c_char * 256)
    ]


def load_librfid_c_library():
    """Nạp thư viện build/librfid_api.so và gán argtypes / restype cho các hàm C ABI."""
    lib = ctypes.CDLL(str(LIBRARY_PATH))

    # General C ABI bindings
    lib.librfid_api_open.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.librfid_api_open.restype = ctypes.c_int
    lib.librfid_api_close.argtypes = [ctypes.c_void_p]

    lib.librfid_api_set_work_mode.argtypes = [ctypes.c_void_p, ctypes.c_uint8, ctypes.c_int]
    lib.librfid_api_set_buzzer.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_int]
    lib.librfid_api_set_power.argtypes = [ctypes.c_void_p, ctypes.c_uint8, ctypes.c_int]
    lib.librfid_api_start_inventory.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.librfid_api_stop_inventory.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.librfid_api_next_tag_event.argtypes = [ctypes.c_void_p, ctypes.POINTER(TagEvent), ctypes.c_int]
    lib.librfid_api_read.argtypes = [ctypes.c_void_p, ctypes.POINTER(ReadRequest), ctypes.POINTER(ReadResponse), ctypes.c_int]
    lib.librfid_api_write.argtypes = [ctypes.c_void_p, ctypes.POINTER(WriteRequest), ctypes.POINTER(WriteResponse), ctypes.c_int]

    for name in ("librfid_api_set_work_mode", "librfid_api_set_buzzer", "librfid_api_set_power", 
                "librfid_api_start_inventory", "librfid_api_stop_inventory", 
                "librfid_api_next_tag_event", "librfid_api_read", "librfid_api_write"):
        getattr(lib, name).restype = ctypes.c_int

    lib.librfid_api_status_name.argtypes = [ctypes.c_int]
    lib.librfid_api_status_name.restype = ctypes.c_char_p

    # Webmin Whitelist C ABI binding
    lib.librfid_webmin_connect_by_whitelist.argtypes = [
        ctypes.POINTER(WebminConnectRequest),
        ctypes.POINTER(WebminConnectResponse),
        ctypes.POINTER(ctypes.c_void_p)
    ]
    lib.librfid_webmin_connect_by_whitelist.restype = ctypes.c_int

    return lib
