"""Open the source-only MIRA desktop with independently approved Windows test versions."""
from __future__ import annotations

import argparse
from functools import partial
from pathlib import Path
import stat

from desktop.app import main as desktop_main, trusted_updater
from platform_core.https_transport import _parse, _private_directory
from platform_core.local_windows_approval import LocalWindowsTestLaunch, read_local_windows_approval
from platform_core.version_store import VersionStore
from platform_core.windows_game_install import _windows_launch_supported
from tuf.api.exceptions import RepositoryError
from tuf.api.metadata import Metadata, Root


def _directory(path: Path) -> Path:
    _private_directory(path)
    if path.resolve(strict=True) != path or (
        getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("测试目录不能是链接或重解析点。")
    return path


def configuration(args) -> LocalWindowsTestLaunch:
    if not _windows_launch_supported():
        raise ValueError("本地测试入口仅支持 Windows。")
    _parse(args.feed)
    root = args.feed_root
    if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_file():
        raise ValueError("需要独立取得的绝对本地 TUF 根文件。")
    with root.open("rb") as stream:
        bootstrap = stream.read(512 * 1024 + 1)
    if not 0 < len(bootstrap) <= 512 * 1024 or not isinstance(Metadata.from_bytes(bootstrap).signed, Root):
        raise ValueError("需要有效的本地 TUF 根文件。")
    cache, home = _directory(args.feed_cache), _directory(args.version_store)
    if cache.is_relative_to(home) or home.is_relative_to(cache):
        raise ValueError("TUF 缓存和游戏版本仓必须是分开的目录。")
    approval = read_local_windows_approval(args.approval, expected_sha256=args.approval_sha256)
    if approval.app_id in {"unbroken-frontier", "platform-check"}:
        raise ValueError("此应用不使用独立开发者测试入口。")
    _directory(home / "blobs")
    store = VersionStore(home, approval.app_id, approval.channel, create=False)
    target = approval.version_options(store, sequence=args.install_sequence)
    current = store.state()["current"]
    if current is not None:
        approved = approval.version_options(store, sequence=current.sequence)
        if current.sha256 != approved["approved_sha256"]:
            raise ValueError("现有活动版本不匹配本地批准。")
    return LocalWindowsTestLaunch(
        approval, store, current.sequence if current else target["approved_sequence"],
        install_sequence=target["approved_sequence"],
        open_updater=partial(trusted_updater, args.feed, root, cache),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", required=True)
    for option in ("feed-root", "feed-cache", "approval", "version-store"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--approval-sha256", required=True)
    parser.add_argument("--install-sequence", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        host = configuration(args)
    except (OSError, ValueError, RepositoryError, RecursionError) as error:
        parser.exit(2, f"本地 Windows 测试配置被拒：{error}\n")
    return desktop_main(["--feed", args.feed, "--feed-root", str(args.feed_root),
                         "--feed-cache", str(args.feed_cache)], local_windows_test_launch=host)


if __name__ == "__main__":
    main()
