"""Prepare a verified Windows ZIP in private scratch storage; never execute it."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import os
import re
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from .catalog import check_stream, require
from .version_store import CachedRelease

_MAX_FILES = 8192
_MAX_FILE = 2 * 1024**3
_MAX_EXPANDED = 4 * 1024**3
_MAX_ARCHIVE = 2 * 1024**3
_BLOCK = 1024 * 1024
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", re.ASCII)
_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9 ._-]{0,79}", re.ASCII)


@dataclass(frozen=True)
class DesktopCandidate:
    directory: Path
    executable: Path


def _parts(name):
    parts = tuple(name.split("/"))
    require(
        len(name) <= 180 and len(parts) <= 12 and all(
            _SEGMENT.fullmatch(part) and not part.endswith((".", " "))
            and not _RESERVED.fullmatch(part.split(".", 1)[0].rstrip(" ").upper())
            for part in parts
        ), "Windows 制品包含不安全的相对路径",
    )
    return parts


def _plan(archive, launcher):
    entries = archive.infolist()
    require(0 < len(entries) <= _MAX_FILES, "Windows 制品文件数量无效")
    total = 0
    nodes = {}  # case-folded prefix -> (original spelling, kind, explicit)
    planned = []
    for member in entries:
        raw_name = member.orig_filename
        directory = raw_name.endswith("/")
        parts = _parts(raw_name[:-1] if directory else raw_name)
        require(raw_name == member.filename, "Windows 制品文件名无效")
        unix_type = stat.S_IFMT(member.external_attr >> 16)
        attrs = member.external_attr & 0xFFFF
        require(
            unix_type in (0, stat.S_IFDIR if directory else stat.S_IFREG)
            and not attrs & 0x408  # volume labels and reparse points
            and (directory or not attrs & 0x10),
            "Windows 制品仅允许普通文件和目录",
        )
        require(
            not member.flag_bits & 0x1
            and member.compress_type in (ZIP_STORED, ZIP_DEFLATED),
            "Windows 制品含加密或不支持的压缩方式",
        )
        require(0 <= member.file_size <= _MAX_FILE and
                (not directory or member.file_size == 0), "Windows 制品单文件大小无效")
        total += member.file_size
        require(total <= _MAX_EXPANDED, "Windows 制品解包尺寸超出上限")
        for depth in range(1, len(parts) + 1):
            prefix = parts[:depth]
            key = tuple(p.lower() for p in prefix)
            explicit = depth == len(parts)
            kind = "dir" if not explicit or directory else "file"
            prior = nodes.get(key)
            require(
                prior is None or (
                    prior[0] == prefix and prior[1] == kind and not (explicit and prior[2])
                ), "Windows 制品含相互冲突的路径",
            )
            nodes[key] = (prefix, kind, explicit or (prior is not None and prior[2]))
        planned.append((member, parts, directory))
    wanted = nodes.get(tuple(p.lower() for p in launcher))
    require(wanted == (launcher, "file", True), "缺少指定的 Windows 启动文件")
    return planned


@contextmanager
def prepare_desktop_candidate(path: Path, record: CachedRelease, *, scratch: Path, entrypoint: str):
    """Yield a disposable candidate from VersionStore validation/health callbacks.

    The caller must supply an independently authenticated record and a private,
    local scratch directory inaccessible to other users. The entrypoint is
    integration-owned, not a shell command. This rechecks artifact bytes but is
    not a native signer/PE check. No path returned here survives context exit.
    """
    require(type(record) is CachedRelease, "缺少已验证的发行记录")
    record.check()
    require(record.kind == "zip" and record.size <= _MAX_ARCHIVE, "Windows ZIP 制品类型或大小无效")
    require(type(entrypoint) is str and entrypoint.lower().endswith(".exe"), "Windows 启动文件无效")
    launcher = _parts(entrypoint)
    path, scratch = Path(path), Path(scratch)
    require(path.is_file() and not path.is_symlink(), "不是普通制品文件")
    require(scratch.is_dir() and not scratch.is_symlink(), "候选区应为私有普通目录")
    with path.open("rb") as stream:
        require(os.fstat(stream.fileno()).st_size == record.size, "制品大小不匹配")
        check_stream(stream, record.size, record.sha256)
        stream.seek(0)
        with ZipFile(stream) as archive:
            planned = _plan(archive, launcher)
            with TemporaryDirectory(dir=scratch, prefix=".desktop-") as temp:
                private = Path(temp)
                work = private / "unpacking"
                work.mkdir(mode=0o700)
                for member, parts, directory in planned:
                    target = work.joinpath(*parts)
                    if directory:
                        target.mkdir(mode=0o700, parents=True, exist_ok=True)
                        continue
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    with archive.open(member) as source, target.open("xb") as output:
                        count = 0
                        while block := source.read(_BLOCK):
                            count += len(block)
                            require(count <= member.file_size, "解包文件大小不匹配")
                            output.write(block)
                        require(count == member.file_size, "解包文件大小不匹配")
                ready = private / "candidate"
                work.rename(ready)
                yield DesktopCandidate(ready, ready.joinpath(*launcher))
