"""User-scoped Windows backup for the local WorkMetr installation."""
import ctypes
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _transform(data: bytes, *, encrypt: bool) -> bytes:
    buffer = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buffer))
    output = _Blob()
    api = ctypes.WinDLL("crypt32", use_last_error=True)
    transform = api.CryptProtectData if encrypt else api.CryptUnprotectData
    if not transform(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.data))


def location():
    return Path(os.environ["LOCALAPPDATA"]) / "WorkMetr" / "superjob.dpapi"


def read_backup():
    if os.name != "nt" or not os.getenv("LOCALAPPDATA"):
        return ""
    try:
        return _transform(location().read_bytes(), encrypt=False).decode("utf8").strip()
    except (OSError, UnicodeError):
        return ""


def save_backup(key):
    if not key or os.name != "nt" or not os.getenv("LOCALAPPDATA"):
        return False
    target = location()
    if read_backup() == key:
        return True
    payload = _transform(key.encode("utf8"), encrypt=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as out:
        out.write(payload)
    os.replace(out.name, target)
    return read_backup() == key
