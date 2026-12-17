"""Explicit, offline Platform Check fixture launch; this is not a game installer."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import platform
import stat
import subprocess
from tempfile import TemporaryDirectory

# Exact integration-produced test binaries. Never populated by the catalog,
# command line, package metadata, arbitrary publisher keys, or downloads.
PINS = {
    "Windows": {
        "A": "d91c4abd8769a44c2db524735b479884ddb12cbdeebd4ecf3144087c594409e9",
        "B": "195d62bcaea63594fbf5154ed9629674fe95de5066396b260fc8b04b6279e215",
    },
    "Linux": {
        "A": "8d509a8a6778111aec18c7440c6d15af764136587b50e6a28bee942412ee81fd",
        "B": "3a08b1e19a07c6bac6bac208187b79261692dfa2cb385a3f8aa307278a61744e",
    },
}


def launch(binary: Path, slot: str, *, action: str = "display", state_dir: Path | None = None) -> int:
    system = platform.system()
    if system not in PINS or platform.machine().lower() not in ("amd64", "x86_64") or slot not in PINS[system]:
        raise ValueError("此测试仅支持 Windows/Linux x64 的内置 A/B 信任名单")
    if action not in ("display", "read", "write") or ((state_dir is None) != (action == "display")):
        raise ValueError("仅可显示版本或显式读写独立测试标记")
    args = []
    if state_dir is not None:
        attrs = state_dir.lstat()
        if (not state_dir.is_absolute() or not stat.S_ISDIR(attrs.st_mode)
                or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("请指定绝对路径的独立测试目录")
        args = ["--test-state", action, str(state_dir)]

    if not stat.S_ISREG(binary.lstat().st_mode):
        raise ValueError("请选择普通测试文件")
    with binary.open("rb") as f:
        data = f.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024 or sha256(data).hexdigest() != PINS[system][slot]:
        raise ValueError("文件与内置 Platform Check 版本摘要不一致，未启动")

    # The verified bytes alone are copied into a fresh OS-private directory.
    # No caller-controlled CWD, neighboring executable content, or shell.
    with TemporaryDirectory(prefix="frontier-fixture-") as tmp:
        name = "platform-check.exe" if system == "Windows" else "platform-check"
        executable = Path(tmp) / name
        executable.write_bytes(data)
        executable.chmod(0o700)
        env = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows")} if system == "Windows" else {}
        options = {}
        if system == "Windows" and action == "display":
            # The fixture has a console subsystem for diagnostics but its
            # interactive version dialog does not need a new console.
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        return subprocess.run([str(executable), *args], cwd=tmp, env=env, check=False, **options).returncode


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("slot", choices=("A", "B"))
    parser.add_argument("binary", type=Path)
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--state-action", choices=("read", "write"))
    args = parser.parse_args(argv)
    try:
        return launch(args.binary, args.slot, action=args.state_action or "display", state_dir=args.state_dir)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
