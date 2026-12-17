"""Check shipped PE entry points use GUI and console subsystems respectively."""
from argparse import ArgumentParser
from pathlib import Path
import struct


def check_subsystem(executable, expected):
    with executable.open("rb") as file:
        dos = file.read(64)
        if len(dos) != 64 or dos[:2] != b"MZ":
            raise ValueError(f"{executable.name}: missing DOS header")
        file.seek(struct.unpack_from("<I", dos, 60)[0])
        pe = file.read(94)
    # Signature 4 bytes + COFF header 20 bytes, then OptionalHeader.Subsystem
    # at offset 68 for both PE32 and PE32+.
    if (len(pe) != 94 or pe[:4] != b"PE\0\0"
            or struct.unpack_from("<H", pe, 20)[0] < 70
            or struct.unpack_from("<H", pe, 24)[0] not in (0x10B, 0x20B)):
        raise ValueError(f"{executable.name}: invalid PE header")
    subsystem = struct.unpack_from("<H", pe, 92)[0]
    if subsystem != expected:
        raise ValueError(f"{executable.name}: expected subsystem {expected}, found {subsystem}")
    print(f"{executable.name}: PE subsystem {subsystem} matches packaging intent")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    check_subsystem(args.directory / "FrontierHub.exe", 2)
    check_subsystem(args.directory / "FrontierHub-CLI.exe", 3)


if __name__ == "__main__":
    main()
