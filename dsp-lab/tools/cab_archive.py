"""Minimal reader for the vendor ARM archive (no `ar`/`llvm-ar` command).

The CMSIS library is a GNU `ar` archive containing ELF32 ARM relocatable
objects.  This module parses the `!<arch>` container by hand, resolves long
member names through the `//` string table and resolves symbols through the
`/` symbol table.  It is only used to read the vendor library from the
checkout; nothing is written back and no member is redistributed.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct

ARCHIVE_MAGIC = b"!<arch>\n"
HEADER_SIZE = 60


class ArchiveError(ValueError):
    pass


@dataclass(frozen=True)
class ArchiveMember:
    name: str
    header_offset: int
    body_offset: int
    body: bytes


@dataclass(frozen=True)
class Archive:
    path: Path
    members: tuple[ArchiveMember, ...]
    symbol_table: dict[str, int]  # symbol -> header offset

    def member(self, name: str) -> ArchiveMember:
        for member in self.members:
            if member.name == name:
                return member
        raise KeyError(name)

    def member_for_symbol(self, symbol: str) -> ArchiveMember:
        try:
            offset = self.symbol_table[symbol]
        except KeyError as error:
            raise KeyError(f"symbol {symbol!r} not in archive symbol table") from error
        for member in self.members:
            if member.header_offset == offset:
                return member
        raise ArchiveError(f"symbol {symbol!r} points to unknown member offset 0x{offset:x}")


def _parse_symbol_table(body: bytes) -> dict[str, int]:
    if len(body) < 4:
        return {}
    # This archive was produced by ARM's armar, which stores the number of
    # symbols in the first 32-bit big-endian word (GNU ar stores the byte size
    # of the offset array there instead; for either layout the offset array is
    # followed by that many NUL-terminated names).
    count = struct.unpack(">I", body[:4])[0]
    if count * 4 + 4 > len(body):
        # GNU layout: the field is the byte size of the offset array.
        count = count // 4
    if count * 4 + 4 > len(body):
        raise ArchiveError("malformed archive symbol table")
    offsets = struct.unpack(f">{count}I", body[4:4 + count * 4])
    names = body[4 + count * 4:]
    table: dict[str, int] = {}
    for offset in offsets:
        end = names.find(b"\x00")
        if end < 0:
            raise ArchiveError("unterminated symbol name")
        name = names[:end].decode("latin1")
        names = names[end + 1:]
        table[name] = offset
    return table


def read_archive(path: Path) -> Archive:
    data = Path(path).read_bytes()
    if not data.startswith(ARCHIVE_MAGIC):
        raise ArchiveError("not an ar archive")
    position = len(ARCHIVE_MAGIC)
    raw_members: list[tuple[str, int, int, bytes]] = []
    string_table = b""
    while position + HEADER_SIZE <= len(data):
        header = data[position:position + HEADER_SIZE]
        raw_name = header[0:16].decode("latin1").rstrip()
        try:
            size = int(header[48:58].decode("ascii").strip())
        except ValueError as error:
            raise ArchiveError(f"bad member size at 0x{position:x}") from error
        body = data[position + HEADER_SIZE:position + HEADER_SIZE + size]
        if len(body) != size:
            raise ArchiveError("truncated member")
        raw_members.append((raw_name, position, position + HEADER_SIZE, body))
        position += HEADER_SIZE + size + (size & 1)

    string_table = next((body for name, _, _, body in raw_members if name == "//"), b"")

    def resolve(raw_name: str) -> str:
        name = raw_name.rstrip()
        if name.startswith("/") and name[1:].isdigit():
            offset = int(name[1:])
            end = string_table.find(b"/\n", offset)
            if end < 0:
                raise ArchiveError("unterminated long member name")
            return string_table[offset:end].decode("latin1")
        return name.rstrip("/")

    members = tuple(
        ArchiveMember(resolve(raw_name), header_offset, body_offset, body)
        for raw_name, header_offset, body_offset, body in raw_members
    )
    symbol_body = next((body for name, _, _, body in raw_members if name.rstrip() == "/"), b"")
    symbols = _parse_symbol_table(symbol_body) if symbol_body else {}
    return Archive(path=Path(path), members=members, symbol_table=symbols)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="list/inspect the CMSIS ar archive")
    parser.add_argument("archive", nargs="?",
                        default=str(Path(__file__).resolve().parents[2]
                                    / "SDK/CMSIS/Lib/ARM/arm_cortexM7lfsp_math.lib"))
    parser.add_argument("--symbol")
    args = parser.parse_args()
    archive = read_archive(Path(args.archive))
    print(f"members={len(archive.members)} symbols={len(archive.symbol_table)}")
    if args.symbol:
        member = archive.member_for_symbol(args.symbol)
        print(f"symbol={args.symbol} member={member.name} header=0x{member.header_offset:x} "
              f"body=0x{member.body_offset:x} size={len(member.body)}")
    else:
        for member in archive.members[:5]:
            print(f"{member.header_offset:10d} {len(member.body):8d} {member.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
