"""Link the FW 1.3.2 sound selector to an authenticated in-build V7.4.1 pair."""
from pathlib import Path
import hashlib
import json
import re
import struct
import subprocess
import tempfile
import zipfile

import capstone
from elftools.elf.elffile import ELFFile
from project.v731_fine_alo_c21.fine_link import identity

HERE = Path(__file__).resolve().parent
MAIN, PEER, STAMP = "AUTOEXEC.BIN", "S1_AUTOEXEC.BIN", 0x178030


def load(p):
    return json.loads(p.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


BANK, SIZE, PART, PHOTO = 0x3ab790, 0x4000, 0x1800, 0x3af790
SRC = (0xb0800, 0xb2800)
EARLY = 0x90b0580
SOURCES = ["entry.S", "audio.c", "page.c", "picker.c", "picker.S", "publish.c", "preview.c", "preview.S"]
IMPORTS = {
    "photo_card_load": 0x3d064c, "photo_card_crc": 0x3d070c, "photo_card_save": 0x3d0758,
    "photo_menu": 0x3dd1f0, "photo_ui_note_parent": 0x3fb000, "sound_state": 0x3df600,
    "photo_service_tick": 0x3df2a0, "volume_receipt": 0x3df7e0,
}
# Gateways in private Main code. Control never passes an audio choice to a camera property setter.
BRANCHES = [
    (0x3d37f4, "af4b0f94", "bl", "snd_preview_publish"),
    (0x3fd0e0, "1f050071", "b", "snd_picker_focus_gate"),
    (0x3fd1b0, "080000b0", "b", "snd_picker_close_gate"),
    (0x3fc768, "080000d0", "b", "snd_picker_teardown_gate"),
    (0x3d34ec, "41270094", "bl", "sound_menu"),
    (0x3d3620, "81100054", "b.ne", "snd_set_gate"),
    (0x3fc5f4, "91faff97", "bl", "snd_picker_factory"),
    (0x3fbf30, "150000d0", "b", "snd_picker_rows_gate"),
    (0x3fd2b4, "1f150071", "b", "snd_picker_back_gate"),
    (0x3fd310, "1f090071", "b", "snd_picker_accept_gate"),
    (0x3dee44, "6f42ff17", "b", "sound_tick"),
    (0x90b0000, "080090d2", "b", "snd_prepare"),
]


def offset(a):
    if PHOTO <= a < 0x3ff790:
        return a - PHOTO + 0x148000
    assert 0x9000000 <= a < 0x9198000
    return a - 0x9000000


def branch(kind, site, target):
    delta = target - site
    assert delta % 4 == 0
    if kind == "b.ne":
        assert -(1 << 20) <= delta < 1 << 20
        op = 0x54000001 | ((delta // 4 & 0x7ffff) << 5)
    else:
        assert -(1 << 27) <= delta < 1 << 27
        op = {"b": 0x14000000, "bl": 0x94000000}[kind] | (delta // 4 & 0x3ffffff)
    return struct.pack("<I", op)


def compile_code(llvm, stage, meta):
    flags = ["--target=aarch64-none-elf", "-Oz", "-mgeneral-regs-only", "-ffreestanding",
             "-fno-stack-protector", "-ffunction-sections", "-fdata-sections", "-fno-builtin",
             "-ffixed-x18", "-mcmodel=tiny", "-mno-outline-atomics", "-fno-unwind-tables", "-Wall", "-Werror"]
    objs = []
    usage = {}
    for name in SOURCES:
        obj = stage / (name + ".o")
        extra = ["-fstack-usage"] if name.endswith(".c") else []
        subprocess.run([llvm/"clang", *flags, *extra, "-c", HERE/name, "-o", obj], check=True)
        objs.append(obj)
    for f in stage.glob("*.su"):
        for row in f.read_text().splitlines():
            name, value, mode = row.split("\t")
            assert mode == "static"
            usage[name.split(":")[-1]] = int(value)
    assert usage and max(usage.values()) < 1024
    imports = []
    for key, addr in IMPORTS.items():
        assert int(meta["symbols"][key], 16) == addr
        imports.append("--defsym=" + key + "=" + hex(addr))
    elf = stage/"bank.elf"
    subprocess.run([llvm/"ld.lld", "--no-undefined", "--build-id=none", *imports,
                    "-T", HERE/"bank.ld", *objs, "-o", elf], check=True)
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    bank = bytearray(SIZE)
    sections, early, top = [], None, BANK
    with elf.open("rb") as fp:
        obj = ELFFile(fp)
        symbols = {s.name:s["st_value"] for s in obj.get_section_by_name(".symtab").iter_symbols()
                   if s.name and not s.name.startswith("$") and isinstance(s["st_shndx"], int)}
        for sec in obj.iter_sections():
            if not sec["sh_flags"] & 2 or not sec["sh_size"]:
                continue
            a, n = sec["sh_addr"], sec["sh_size"]
            assert sec.name in (".early_sound", ".text", ".data", ".rodata", ".bss"), sec.name
            if sec.name == ".early_sound":
                assert a == EARLY and a+n <= SRC[0]+0x9000000
                early = sec.data()
            else:
                assert top <= a and a+n <= BANK+SIZE
                top = a+n
                if sec.name != ".bss":
                    assert a+n <= BANK+PART*2
                    bank[a-BANK:a-BANK+n] = sec.data()
                else:
                    assert sec["sh_type"] == "SHT_NOBITS"
            if sec["sh_flags"] & 4:
                inst = list(md.disasm(sec.data(),a))
                assert sum(i.size for i in inst) == n
                assert not [(i.mnemonic,i.op_str) for i in inst
                            if re.search(r'\b(?:[bhsdqvz][0-9]+|[wx]18)\b',i.op_str)
                            or i.mnemonic in ("msr","svc","hvc","smc","sys","tlbi")]
            sections.append(dict(name=sec.name,address=hex(a),bytes=n,end_exclusive=hex(a+n)))
    assert not any(bank[0x3ae000-BANK:0x3af000-BANK])
    assert early and all(k in symbols for _,_,_,k in BRANCHES)
    assert all(k in symbols for k in ("snd_preview_gate","snd_preview_installed","sound_preview","sound_preview_cancel","sound_preview_valid"))
    assert all(k in symbols for k in ("sound_select","sound_count","sound_name","sound_current",
               "sound_display","sound_error","sound_busy","snd_picker_value","snd_picker_title","snd_picker_start"))
    return bytes(bank), early, symbols, sections, usage


def link(main, peer, meta, llvm, stage_root, version, pins, verify_link):
    if not __debug__ or version not in ("V7.4.2-Dev", "V7.4.2-Slim"):
        raise ValueError("Expected a checked V7.4.2 build")
    parent = version.replace("7.4.2", "7.4.1")
    assert len(main)==0x198000 and len(peer)==0xc800
    assert {MAIN:sha(main),PEER:sha(peer)}==pins
    verify_link(main,peer,parent)
    assert BANK+SIZE==PHOTO
    assert not any(main[0xb0578:0xb2000]) and not any(main[0xb27ac:0xb4000])
    stage_root.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=stage_root) as tmp:
        bank, early, sy, sections, usage = compile_code(llvm,Path(tmp),meta)
    image = bytearray(main)
    replacements = []
    def change(at, expected, body, purpose):
        assert len(expected)==len(body) and main[at:at+len(expected)]==expected,(purpose,hex(at))
        assert all(at+len(body)<=item["offset"] or at>=item["offset"]+item["size"] for item in replacements)
        image[at:at+len(body)] = body
        replacements.append(dict(offset=at,size=len(body),purpose=purpose,
                                 prior=sha(expected),current=sha(body)))
    for i,start in enumerate(SRC):
        change(start,bytes(PART),bank[i*PART:(i+1)*PART],"bank part "+str(i))
    change(offset(EARLY),bytes(len(early)),early,"copy and clear extension")
    for va,expected,kind,label in BRANCHES:
        change(offset(va),bytes.fromhex(expected),branch(kind,va,sy[label]),kind+" "+label)
    # V7.2 records USER_MEM end minus 64 KiB. Keep the high half unchanged.
    assert main[0x10b4:0x10b8]==struct.pack("<I",0xf2a00000 | (0x39<<5))
    for at,reg,old,new in [(0x10b0,0,PHOTO-65536,BANK-65536),(0xb0024,8,PHOTO & ~63,BANK & ~63)]:
        mov=lambda val:struct.pack("<I",0xd2800000 | ((val & 0xffff)<<5) | reg)
        assert old>>16==new>>16
        change(at,mov(old),mov(new),"USER_MEM end operand" if reg==0 else "first cache line")
    tag=identity(version,image,peer)
    change(STAMP,main[STAMP:STAMP+16],tag,"volume pair")
    verify_link(image,peer,version)
    exports={k:hex(v) for k,v in sy.items()}
    menu=dict(bank=hex(BANK),bank_size=SIZE,bank_sha256=sha(bank),symbols=exports,sections=sections,
                            imports={k:hex(v) for k,v in IMPORTS.items()},stack=usage,
                            patches=replacements,source_slots=list(SRC),part_size=PART,
                            photo_group=0,logical_page=6,hardware_tested=False)
    menu.update(preview_page="0xe0b49000",preview_ram="0x3ae000",preview_site="0xe0b49e14",
        preview_root=2,preview_ready=exports["snd_preview_installed"],preview_silence=5400,
        sample_files=[w["name"] for w in load(HERE/"sounds.json")["sounds"]])
    assert sha(bank) == "9117da801c574b1776cdf485f025f5af586a7f5207c6755dd14ec36c3770ec65"
    return bytes(image), bank, menu


def add_sounds(payload, entries):
    samples = load(HERE/"sounds.json")["sounds"]
    assert len(samples)==7 and len(set(w["name"] for w in samples))==7
    for i,w in enumerate(samples,1):
        assert re.fullmatch(f"{i:02d}-[A-Za-z]+[.]WAV",w["name"])
        name = "CFG/SOUND/"+w["name"]
        sound = (HERE/"sounds"/w["name"]).read_bytes()
        assert sha(sound)==w["sha256"] and len(sound)==44+w["samples"]*2
        assert struct.unpack_from("<HHI",sound,20)==(1,1,24000) and struct.unpack_from("<H",sound,34)==(16,)
        assert 2700<=w["samples"]<=48000 and name not in payload
        payload[name]=sound
        entries.append(zipfile.ZipInfo(name,(2026,12,26,0,0,0)))
