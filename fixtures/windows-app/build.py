"""Build standalone fixture versions A/B for Windows x64 or Linux amd64."""
from argparse import ArgumentParser
from pathlib import Path
import os
import subprocess
import zipfile

VERSIONS = {"A": "0.1.0", "B": "0.2.0"}
SOURCE = Path(__file__).resolve().parent


def build(go_bin: str, target: str, output: Path) -> None:
    output = output.resolve()
    env = dict(os.environ, GOOS=target, GOARCH="amd64", CGO_ENABLED="0",
               GOPROXY="off", GOSUMDB="off", GOTOOLCHAIN="local", GOENV="off",
               GOWORK="off", GOFLAGS="", GOEXPERIMENT="")
    name = "platform-check.exe" if target == "windows" else "platform-check"
    for slot, version in VERSIONS.items():
        directory = output / slot
        directory.mkdir(parents=True, exist_ok=True)
        binary = directory / name
        subprocess.run(
            [go_bin, "build", "-trimpath", "-buildvcs=false", "-ldflags",
             f"-s -w -X main.version={version}", "-o", str(binary), "."],
            check=True, cwd=SOURCE, env=env,
        )
        if target == "windows":
            package = directory / "platform-check.zip"
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100755 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr(info, binary.read_bytes())
            print(package)
        print(binary)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--go", default="go", help="path to Go compiler")
    parser.add_argument("--target", choices=("windows", "linux"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.go, args.target, args.output)


if __name__ == "__main__":
    main()
