"""Offline installation of the two code-pinned Platform Check fixtures only."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import platform
import stat
from tempfile import NamedTemporaryFile

from platform_core.preview_launch import PINS, launch


def _reparse(attrs):
    return getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _regular(path):
    attrs = path.lstat()
    if not stat.S_ISREG(attrs.st_mode) or _reparse(attrs):
        raise ValueError("测试制品或状态不是普通文件")


def _verified(path, slot):
    host = platform.system()
    if platform.machine().lower() not in ("amd64", "x86_64") or slot not in PINS.get(host, {}):
        raise ValueError("不支持此测试版本或平台")
    _regular(path)
    with path.open("rb") as stream:
        data = stream.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024 or sha256(data).hexdigest() != PINS[host][slot]:
        raise ValueError("测试制品摘要无效")
    return data


def fixture_prefix():
    return "windows" if platform.system() == "Windows" else "linux"


def _check_root(root):
    attrs = root.lstat()
    if not stat.S_ISDIR(attrs.st_mode) or _reparse(attrs):
        raise ValueError("测试存储位置必须是真实目录")
    if os.name == "posix" and (attrs.st_uid != os.geteuid() or attrs.st_mode & 0o077):
        raise ValueError("测试存储位置必须是用户私有目录")


def read_fixture_state(root):
    """Inspect the activation record without creating a store or locking it."""
    root = Path(root)
    pointer = root / (fixture_prefix() + "-active")
    try:
        _check_root(root)
        _regular(pointer)
        with pointer.open("rb") as stream:
            value = stream.read(4)
    except FileNotFoundError:
        return None, None
    states = {b"A-": ("A", None), b"B-": ("B", None),
              b"AB": ("A", "B"), b"BA": ("B", "A")}
    if value not in states:
        raise ValueError("测试版本记录无效")
    return states[value]


class FixtureBusyError(FileExistsError):
    """The fixture operation could not acquire the existing store lock."""


class FixtureSelectionChanged(ValueError):
    """The active slot no longer matches the version the player selected."""


class FixtureStore:
    """Caller supplies a user-private local app directory, not a shared folder."""

    def __init__(self, root, *, create=True):
        self.root = Path(root)
        if create:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._check_root()
        self._prefix = fixture_prefix()
        self._pointer = self.root / (self._prefix + "-active")

    def _check_root(self):
        _check_root(self.root)

    @contextmanager
    def _locked(self):
        self._check_root()
        path = self.root / (self._prefix + "-switch.lock")
        # No auto-deletion of a lock left by an interrupted process.
        try:
            path.mkdir(mode=0o700)
        except FileExistsError as error:
            raise FixtureBusyError("测试版本仓正在被占用；请稍后重试。") from error
        try:
            yield
        finally:
            path.rmdir()

    def _write(self, dest, data):
        path = None
        try:
            with NamedTemporaryFile(dir=self.root, prefix=".fixture-", delete=False) as tmp:
                path = Path(tmp.name)
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(path, dest)
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    def _binary(self, slot):
        return self.root / (self._prefix + "-" + slot + ".bin")

    def state(self):
        self._check_root()
        return read_fixture_state(self.root)

    def install(self, slot, binary):
        with self._locked():
            active, _ = self.state()
            data = _verified(Path(binary), slot)
            self._write(self._binary(slot), data)
            if active != slot:
                self._write(self._pointer, (slot + (active or "-")).encode("ascii"))
        return slot

    def rollback(self, *, expected_state=None):
        with self._locked():
            active, previous = self.state()
            if expected_state is not None and expected_state != (active, previous):
                raise ValueError("测试版本已改变，请重新核对回退目标")
            if previous is None:
                raise ValueError("没有可恢复的测试版本")
            _verified(self._binary(previous), previous)
            self._write(self._pointer, (previous + active).encode("ascii"))
            return previous

    def uninstall(self, *, expected_state=None):
        """Deactivate first, then remove only known fixture payloads.

        An interrupted cleanup may leave verified files behind, but no active
        version. Repeating this operation after lock recovery removes them.
        """
        with self._locked():
            state = self.state()  # Reject invalid pointer type/content before removing files.
            if expected_state is not None and state != expected_state:
                raise FixtureSelectionChanged("当前测试版本已改变")
            verified = []
            for slot in ("A", "B"):
                path = self._binary(slot)
                try:
                    _verified(path, slot)
                except FileNotFoundError:
                    continue
                verified.append(path)

            # One atomic namespace operation deactivates both versions.
            self._pointer.unlink(missing_ok=True)
            for path in verified:
                path.unlink()

    def open_install_folder(self, expected_slot):
        """Open the existing verified Windows store, never its executable."""
        if os.name != "nt" or platform.system() != "Windows":
            raise OSError("打开测试安装文件夹仅支持 Windows")
        if self.root.drive.startswith("\\") or self.root.resolve(strict=True) != self.root:
            raise ValueError("测试安装文件夹必须是本机规范路径")
        with self._locked():
            active, _ = self.state()
            if active is None or active != expected_slot:
                raise ValueError("当前测试版本已改变")
            _verified(self._binary(active), active)
            if self.root.resolve(strict=True) != self.root:
                raise ValueError("测试安装文件夹已经改变")
            os.startfile(str(self.root), "open")

    def launch(self, *, action="display", state_dir=None, expected_slot=None):
        with self._locked():
            active, _ = self.state()
            if expected_slot is not None and expected_slot != active:
                raise FixtureSelectionChanged("当前测试版本已改变")
            if active is None:
                raise ValueError("尚未安装测试版本")
            path = self._binary(active)
            _verified(path, active)
            return launch(path, active, action=action, state_dir=state_dir)
