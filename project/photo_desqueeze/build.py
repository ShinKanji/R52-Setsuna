"""Build the optional PhotoLCD P1 ZIP from the exact V7.4.2 Slim release."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from elftools.elf.elffile import ELFFile

from project.og_proxy_reboot_c5.build import thumb_call
from project.v731_fine_alo_c21.fine_link import identity, require
from project.v742.link import MAIN, PEER, STAMP, branch, offset, sha
from tools.verify_v731 import verify_startup
from tools.verify_v742 import verify as verify_parent

HERE = Path(__file__).resolve().parent
VERSION = "V7.4.2-Slim-PhotoLCD-P1"
ARCHIVE = "R52_FW132_PhotoLCD_P1_EXPERIMENTAL.zip"
PINS = {
    MAIN: "c40bac013781b877e9163d2219b73babe99326ca657df33c46a3b2594b7b1b07",
    PEER: "0d2be03d3b06674ea0a6ee25cbd29734bfea55d0f1afb2e216b5113bd757e619",
}
# Offset in the existing resident bank, capacity. V7.4.3 uses .edges for DGO.
SLOTS = {
    "main": {".state": (0x78, 4), ".middle": (0x80, 192),
             ".code": (0x900, 0x6b8), ".edges": (0x6930, 192)},
    "peer": {".receive_photo": (0x1b4, 0x4c), ".photo": (0x5dc, 0x1a0),
             ".lookup": (0xd00, 0x34), ".extra": (0xd34, 96)},
}


def compile_bank(name, image, work, zig):
    if name == "main":
        base, start = 0x7a0000, 0xb4000
        flags = ["-target", "aarch64-freestanding-none", "-mcpu=generic+reserve_x18",
                 "-mgeneral-regs-only", "-mno-outline-atomics"]
        sources, entry = ["main.c"], "photo_monitor_menu"
    else:
        base, start = 0x2120000, 0x9800
        flags = ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_a9", "-mfloat-abi=soft"]
        sources, entry = ["peer.S", "peer.c"], "receive_photo"
    target = work / (name + ".elf")
    subprocess.run([
        *zig, "cc", *flags, "-Oz", "-g", "-Wl,--entry=" + entry, "-fno-lto", "-ffreestanding",
        "-fno-stack-protector",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-nostdlib", "-fno-builtin",
        "-fno-pie", "-Wall", "-Wextra", "-Werror", "-Wl,--script=" + str(HERE / (name + ".ld")),
        "-Wl,--no-gc-sections", *(HERE / s for s in sources), "-o", target,
    ], check=True, env={**os.environ, "ZIG_GLOBAL_CACHE_DIR": str(work.resolve() / "cache")})
    with target.open("rb") as f:
        elf = ELFFile(f)
        sections = {s.name: s for s in elf.iter_sections() if s["sh_flags"] & 2 and s["sh_size"]}
        require(sections.keys() == SLOTS[name].keys(), f"Unexpected {name} sections")
        for key, (pos, capacity) in SLOTS[name].items():
            sec, at = sections[key], start + pos
            require(sec["sh_addr"] == base + pos and sec["sh_size"] <= capacity, key)
            require(image[at:at+capacity] == bytes(capacity), "Occupied slot " + key)
            if key == ".state":
                require(sec["sh_type"] == "SHT_NOBITS" and sec["sh_size"] == 4, key)
            else:
                require(sec["sh_type"] == "SHT_PROGBITS" and not sec["sh_flags"] & 1, key)
                image[at:at+sec["sh_size"]] = sec.data()
        symbols = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()
                   if s.name and isinstance(s["st_shndx"], int)}
        require(elf["e_entry"] == symbols[entry], entry)
        return symbols


def link(files, work, zig):
    main, peer = bytearray(files[MAIN]), bytearray(files[PEER])
    a = compile_bank("main", main, work, zig)
    b = compile_bank("peer", peer, work, zig)
    require(peer[0xb8ec:0xb8f0] == bytes(4), "S1 cold state")

    def redirect(image, at, before, after):
        require(len(before) == len(after) == 4 and image[at:at+4] == before, hex(at))
        image[at:at+4] = after

    # Only existing plugin dispatch points. No new camera firmware sites.
    redirect(main, offset(0x3d34ec), branch("bl", 0x3d34ec, 0x3acb70),
             branch("bl", 0x3d34ec, a["photo_monitor_menu"]))
    redirect(main, 0xaf140, branch("b", 0x777140, 0x7a4cb4),
             branch("b", 0x777140, a["photo_monitor_display"]))
    for at, pc, before, symbol in (
        (0x9956, 0x2120156, "08498b63", "receive_photo"),
        (0x6d60, 0x2139b60, "e8f7feb8", "photo_lookup"),
        (0x700e, 0x2139e0e, "e7f7f4bf", "photo_frame"),
    ):
        require(b[symbol] & 1, "Expected Thumb entry " + symbol)
        code = bytearray(thumb_call(pc, b[symbol] & ~1))
        code[3] &= ~0x40  # B.W instead of BL, retaining the original LR.
        redirect(peer, at, bytes.fromhex(before), code)
    main[STAMP:STAMP+16] = identity(VERSION, main, peer)
    files[MAIN], files[PEER] = bytes(main), bytes(peer)
    verify_startup(files[MAIN], files[PEER], VERSION)
    for name, expected in PINS.items():
        require(sha(files[name]) == expected, f"Unexpected P1 output for {name}")


def build(parent, out):
    require(__debug__, "Run Python with assertions enabled")
    require(not out.exists(), "Choose a new output directory")
    zig = [sys.executable, "-m", "ziglang"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        snapshot = work / "R52_V7_4_2_FW132.zip"
        snapshot.write_bytes(parent.read_bytes())
        verify_parent(snapshot)
        with ZipFile(snapshot) as z:
            files = {name: z.read(name) for name in z.namelist()}
        require(subprocess.check_output([*zig, "version"], text=True).strip() == "0.13.0", "Use Zig 0.13.0")
        link(files, work, zig)
        result = work / "result"
        result.mkdir()
        archive = result / ARCHIVE
        with ZipFile(archive, "x") as z:
            for name, blob in sorted(files.items()):
                item = ZipInfo(name, (2026, 12, 27, 0, 0, 0))
                item.create_system = 3
                z.writestr(item, blob, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(archive) as z:
            require(z.namelist() == sorted(files) and all(z.read(k) == v for k, v in files.items()),
                    "ZIP readback failed")
        result.rename(out)
    print(sha((out / ARCHIVE).read_bytes()), out / ARCHIVE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path, help="Original V7.4.2 ZIP")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.parent, args.out)
