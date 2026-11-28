import ctypes
import os
from ctypes import wintypes

DRIVE_FIXED = 3
FILE_BASIC_INFO = 0
FILE_ID_INFO = 18

if os.name == "nt":
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    kernel.GetDriveTypeW.restype = wintypes.UINT
    kernel.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, wintypes.LPDWORD,
        wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPWSTR, wintypes.DWORD,
    ]
    kernel.GetVolumeInformationW.restype = wintypes.BOOL
    kernel.GetFileInformationByHandleEx.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    kernel.GetFileInformationByHandleEx.restype = wintypes.BOOL


class FileBasicInfo(ctypes.Structure):
    _fields_ = [
        ("created", ctypes.c_int64), ("accessed", ctypes.c_int64),
        ("written", ctypes.c_int64), ("changed", ctypes.c_int64),
        ("attributes", wintypes.DWORD),
    ]


class FileIdInfo(ctypes.Structure):
    _fields_ = [("volume", ctypes.c_uint64), ("identifier", ctypes.c_ubyte * 16)]


def supports_cache(path):
    # The library rejects junctions and other reparse points along this path.
    if os.name != "nt" or kernel.GetDriveTypeW(path.anchor) != DRIVE_FIXED:
        return False
    filesystem = ctypes.create_unicode_buffer(32)
    return bool(kernel.GetVolumeInformationW(
        path.anchor, None, 0, None, None, None, filesystem, len(filesystem)
    )) and filesystem.value == "NTFS"


def file_token(stream):
    """Capture NTFS identity and change timestamps from the opened file."""
    handle = msvcrt.get_osfhandle(stream.fileno())
    basic, identity = FileBasicInfo(), FileIdInfo()
    query = kernel.GetFileInformationByHandleEx
    if not query(handle, FILE_BASIC_INFO, ctypes.byref(basic), ctypes.sizeof(basic)):
        return None
    if not query(handle, FILE_ID_INFO, ctypes.byref(identity), ctypes.sizeof(identity)):
        return None
    if not basic.changed or not any(identity.identifier):
        return None
    return [identity.volume, bytes(identity.identifier).hex(),
            basic.created, basic.written, basic.changed]
