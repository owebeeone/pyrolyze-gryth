"""Per-user desktop registry. Only UUID records with a matching lock are managed."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from uuid import uuid4


if os.name == "nt":
    @contextmanager
    def _locked(path, *, owner):
        import pywintypes
        import win32con
        import win32file

        # Delete sharing lets the last concurrent scanner remove a stale lock.
        handle = win32file.CreateFile(
            str(path), win32con.GENERIC_READ | win32con.GENERIC_WRITE,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
            None, win32con.CREATE_NEW if owner else win32con.OPEN_EXISTING,
            win32con.FILE_ATTRIBUTE_NORMAL, None)
        try:
            flags = win32con.LOCKFILE_FAIL_IMMEDIATELY
            if owner:
                flags |= win32con.LOCKFILE_EXCLUSIVE_LOCK
            try:
                win32file.LockFileEx(handle, flags, 1, 0, pywintypes.OVERLAPPED())
            except pywintypes.error as exc:
                if owner or exc.winerror != 33:  # ERROR_LOCK_VIOLATION
                    raise
                yield False
            else:
                yield True
        finally:
            handle.Close()
else:
    import fcntl

    @contextmanager
    def _locked(path, *, owner):
        # flock tracks an open file description even for discovery in the same process.
        with path.open("xb" if owner else "rb") as handle:
            try:
                fcntl.flock(handle, (fcntl.LOCK_EX if owner else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError:
                if owner:
                    raise
                yield False
            else:
                yield True


def validate_name(name):
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError("Expected a non-empty printable instance name")
    return name


def _private_directory(directory):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("Use a private discovery directory")
    if os.name != "nt":
        info = directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("Discovery directory must be owned by the user and not writable by others")
    return directory


@contextmanager
def register(directory, endpoint, instance_name, *, metadata=None, secret=None):
    """Publish one live listener. Only the runtime UUID participates in filenames."""
    uid = uuid4().hex
    entry = dict(instance_id=uid, instance_name=validate_name(instance_name),
                 pid=os.getpid(), endpoint=endpoint, metadata=dict(metadata or {}),
                 started_at=datetime.now(timezone.utc).isoformat())
    data = json.dumps(entry, allow_nan=False)
    directory = _private_directory(directory)
    lock = directory / (uid + ".lock")
    with ExitStack() as stack:
        with _locked(lock, owner=True):
            stack.callback(lock.unlink, missing_ok=True)

            def write(path, contents):
                flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
                fd = os.open(path, flags, 0o600)
                stack.callback(path.unlink, missing_ok=True)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(contents)

            if secret is not None:
                if os.name == "nt":
                    import win32crypt
                    secret = win32crypt.CryptProtectData(secret, "Gryth MCP", None, None, None, 0)
                write(lock.with_suffix(".auth"), secret)
            temp = lock.with_suffix(".tmp")
            record = lock.with_suffix(".json")
            write(temp, data.encode("utf8"))
            temp.replace(record)
            stack.callback(record.unlink, missing_ok=True)
            yield entry


def discover(directory, instance_name=None):
    """Enumerate matching active instances, pruning only records with an abandoned lock."""
    directory = Path(directory)
    if not directory.exists():
        return
    errors = (OSError, ValueError, KeyError)
    if os.name == "nt":
        import pywintypes

        errors += (pywintypes.error,)
    for record in _private_directory(directory).glob("*.json"):
        if not re.fullmatch("[0-9a-f]{32}", record.stem):
            continue
        lock = record.with_suffix(".lock")
        try:
            if lock.is_symlink() or record.is_symlink() or not lock.is_file() or not record.is_file():
                continue
            with _locked(lock, owner=False) as acquired:
                if acquired:
                    record.unlink(missing_ok=True)
                    record.with_suffix(".auth").unlink(missing_ok=True)
                else:
                    entry = json.loads(record.read_text(encoding="utf8"))
                    if (isinstance(entry, dict) and entry.get("instance_id") == record.stem
                            and isinstance(entry.get("metadata"), dict)
                            and (instance_name is None or entry.get("instance_name") == instance_name)):
                        yield {k: entry[k] for k in ("instance_id", "instance_name", "pid",
                                                     "endpoint", "started_at", "metadata")}
            if acquired:
                lock.unlink(missing_ok=True)
        except errors:
            continue


def local_token(directory, instance_id):
    """Read a same-user credential for an automatically provisioned local listener."""
    if not re.fullmatch("[0-9a-f]{32}", instance_id):
        raise ValueError("Invalid instance ID")
    path = _private_directory(directory) / (instance_id + ".auth")
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError("No local credential")
    if os.name != "nt":
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Unsafe local credential permissions")
    data = path.read_bytes()
    if os.name == "nt":
        import win32crypt
        data = win32crypt.CryptUnprotectData(data, None, None, None, 0)[1]
    return data.decode("ascii")
