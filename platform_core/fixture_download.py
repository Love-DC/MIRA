"""Download one explicitly selected Windows preview fixture; never install or run it."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from .https_transport import build_https_updater, _private_directory
from .preview_launch import PINS
from .signed_release import stage_signed_release

_LIMIT = 8 * 1024 * 1024
_NAME = "platform-check.exe"


def stage_fixture(updater, slot, directory, *, highest_sequence=0):
    """Write new, verified fixture bytes into an existing private destination."""
    expected = PINS["Windows"].get(slot)
    if expected is None:
        raise ValueError("仅支持测试版本 A/B")
    directory = Path(directory).absolute()
    _private_directory(directory)
    output = directory / _NAME
    with stage_signed_release(updater, app_id="platform-check", channel="preview",
                              platform="windows", arch="x86_64",
                              highest_sequence=highest_sequence) as release:
        if release.kind != "zip" or release.path.stat().st_size > _LIMIT:
            raise ValueError("测试制品不是受支持的 ZIP")
        with ZipFile(release.path) as archive:
            entries = archive.infolist()
            if len(entries) != 1 or entries[0].orig_filename != _NAME or entries[0].file_size > _LIMIT:
                raise ValueError("预览 ZIP 必须只含测试程序")
            with archive.open(entries[0]) as stream:
                data = stream.read(_LIMIT + 1)
        if len(data) > _LIMIT or sha256(data).hexdigest() != expected:
            raise ValueError("测试程序与所选版本的内置摘要不符")
        with TemporaryDirectory(prefix=".mira-download-", dir=directory) as work:
            scratch = Path(work) / _NAME
            scratch.write_bytes(data)
            # Publish without overwriting even if another process stages concurrently.
            os.link(scratch, output)
        return output


def main(argv=None):
    from tuf.api.exceptions import DownloadError, RepositoryError

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("slot", choices=("A", "B"))
    parser.add_argument("--feed", required=True)
    parser.add_argument("--root", required=True, type=Path, help="independently trusted TUF root")
    parser.add_argument("--cache", required=True, type=Path, help="existing private metadata directory")
    parser.add_argument("--directory", required=True, type=Path, help="existing private A or B directory")
    parser.add_argument("--highest-sequence", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        cache = args.cache.absolute()
        _private_directory(cache)
        lock = cache / ".frontier-desktop.lock"
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.close(fd)
            if args.root.is_symlink() or not args.root.is_file():
                raise ValueError("需要单独提供的可信根文件")
            with args.root.open("rb") as stream:
                root = stream.read(512 * 1024 + 1)
            updater = build_https_updater(base_url=args.feed, bootstrap=root, cache_dir=cache)
            output = stage_fixture(updater, args.slot, args.directory, highest_sequence=args.highest_sequence)
        finally:
            lock.unlink()
    except (OSError, ValueError, RuntimeError, BadZipFile, DownloadError, RepositoryError) as error:
        parser.exit(1, f"无法暂存测试程序：{error}\n")
    print(f"已验证并暂存：{output}。尚未安装或启动。")


if __name__ == "__main__":
    main()
