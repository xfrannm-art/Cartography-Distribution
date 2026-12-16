import ctypes
import os
from pathlib import Path


class ExecutableVersionError(RuntimeError):
    pass


class _VSFixedFileInfo(ctypes.Structure):
    _fields_ = [
        ("signature", ctypes.c_uint32),
        ("struct_version", ctypes.c_uint32),
        ("file_version_ms", ctypes.c_uint32),
        ("file_version_ls", ctypes.c_uint32),
        ("product_version_ms", ctypes.c_uint32),
        ("product_version_ls", ctypes.c_uint32),
        ("file_flags_mask", ctypes.c_uint32),
        ("file_flags", ctypes.c_uint32),
        ("file_os", ctypes.c_uint32),
        ("file_type", ctypes.c_uint32),
        ("file_subtype", ctypes.c_uint32),
        ("file_date_ms", ctypes.c_uint32),
        ("file_date_ls", ctypes.c_uint32),
    ]


def read_executable_version(executable):
    if os.name != "nt":
        return None

    executable = Path(executable)
    if not executable.is_file():
        return None

    version_api = ctypes.WinDLL("version", use_last_error=True)
    get_info_size = version_api.GetFileVersionInfoSizeW
    get_info_size.argtypes = [
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    get_info_size.restype = ctypes.c_uint32
    ignored = ctypes.c_uint32()
    size = get_info_size(str(executable), ctypes.byref(ignored))
    if not size:
        return None

    get_info = version_api.GetFileVersionInfoW
    get_info.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    get_info.restype = ctypes.c_int
    buffer = ctypes.create_string_buffer(size)
    buffer_pointer = ctypes.cast(buffer, ctypes.c_void_p)
    if not get_info(str(executable), 0, size, buffer_pointer):
        error = ctypes.get_last_error()
        raise ExecutableVersionError(
            f"Windows could not read version metadata from {executable} "
            f"(error {error})."
        )

    query_value = version_api.VerQueryValueW
    query_value.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_uint),
    ]
    query_value.restype = ctypes.c_int
    value_pointer = ctypes.c_void_p()
    value_length = ctypes.c_uint()
    if not query_value(
        buffer_pointer,
        "\\",
        ctypes.byref(value_pointer),
        ctypes.byref(value_length),
    ):
        error = ctypes.get_last_error()
        raise ExecutableVersionError(
            f"Windows could not read the fixed version metadata from "
            f"{executable} (error {error})."
        )
    if value_length.value < ctypes.sizeof(_VSFixedFileInfo):
        raise ExecutableVersionError(
            f"The version metadata in {executable} is incomplete."
        )

    fixed_info = ctypes.cast(
        value_pointer,
        ctypes.POINTER(_VSFixedFileInfo),
    ).contents
    if fixed_info.signature != 0xFEEF04BD:
        raise ExecutableVersionError(
            f"The version metadata in {executable} is invalid."
        )

    version = (
        fixed_info.file_version_ms >> 16,
        fixed_info.file_version_ms & 0xFFFF,
        fixed_info.file_version_ls >> 16,
        fixed_info.file_version_ls & 0xFFFF,
    )
    while len(version) > 1 and version[-1] == 0:
        version = version[:-1]
    return version
