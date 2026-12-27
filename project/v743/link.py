"""Build FW132 V7.4.3 from the verified V7.4.2 Slim stage, without a device."""
from pathlib import Path
from hashlib import sha256
import tempfile
import subprocess
import struct
from elftools.elf.elffile import ELFFile

HERE=Path(__file__).resolve().parent/"slim"
VERSION="V7.4.3-Slim"
BASE="V7.4.2-Slim"
STAMP=0x178030
PINS=("558e0e989f5799c4f8a57f56a640f1dd49c7a35078d2f5ee32361570465d2f4a","804a3426e49e4715b8e88b98a613520cc142d8070901bf1858848804bf5f2206")
# (load address, length reserved in the existing module)
SLOTS={
 "power":{".aux":(0x3df630,256),".receipt":(0x3df730,48),".power":(0x3fee50,432)},
 "awb":{".lookup":(0x3bff70,144),".select":(0x3cce80,384),".capture":(0x3d7ef4,268),
        ".install":(0x3c2860,288),".page":(0x3c3f10,240),".gate":(0x3ccb90,112),".edits":(0x3ded44,188)},
 "reference":{".reference":(0x3dfb00,1280)},
 "preview":{".render":(0x3ab100,512),".stage":(0x3ccc00,640),".rows":(0x3ced40,592),
            ".line":(0x7a6924,220),".entry":(0x7a6b00,1024),".early":(0x90b05d0,48)},
 "route":{".route":(0x213ec0c,40)}}
SOURCES={"power":["power.c"],"awb":["awb.c","awb.S"],"reference":["gate.S","reference.c"],
         "preview":["sender.c","gateway.S","scale.c","sample.c","line.S","early.S"],"route":["route.S"]}


def sha(data):
    return sha256(data).hexdigest()


def offset(addr):
    if addr==0x3ab100:return 0xb0600
    if 0x3af790<=addr<0x3ff790:return addr-0x3af790+0x148000
    if 0x7a0000<=addr<0x7a8000:return addr-0x7a0000+0xb4000
    if addr==0x90b05d0:return 0xb05d0
    if addr==0x213ec0c:return 0x4e0c
    raise ValueError(hex(addr))


def compile_all(llvm,tmp):
    base=["-ffreestanding","-fno-stack-protector","-ffunction-sections","-fdata-sections",
          "-fno-builtin","-Oz","-Wall","-Werror","-fstack-usage"]
    extra=["-fomit-frame-pointer","-mgeneral-regs-only","-ffixed-x18","-mcmodel=tiny",
           "-mno-outline-atomics","-fno-unwind-tables","-Wextra"]
    blocks,syms,depth={},{},{}
    for key,sources in SOURCES.items():
        target=["--target=thumbv7a-none-eabi","-mcpu=cortex-a9","-mthumb","-mfloat-abi=soft"] if key=="route" else ["--target=aarch64-none-elf"]
        objs=[]
        for src in sources:
            obj=tmp/(src+".o")
            flags=[]
            if src.endswith(".c"):
                flags=base.copy()
                if key!="preview":flags+=extra
                elif src!="scale.c":flags+=["-mgeneral-regs-only","-ffixed-x18"]
            subprocess.run([llvm/"clang",*target,*flags,"-c",HERE/src,"-o",obj],check=True)
            objs.append(obj)
        elf=tmp/(key+".elf")
        subprocess.run([llvm/"ld.lld","--no-undefined",*(["--gc-sections"] if key=="preview" else []),"--build-id=none",
                        "-T",HERE/(key+".ld"),*objs,"-o",elf],check=True)
        with elf.open("rb") as fp:
            e=ELFFile(fp)
            sections={s.name:s for s in e.iter_sections() if s["sh_flags"]&2 and s["sh_size"]}
            assert sections.keys()==SLOTS[key].keys(),(key,sections.keys())
            syms[key]={s.name:s["st_value"] for s in e.get_section_by_name(".symtab").iter_symbols()
                       if s.name and not s.name.startswith("$") and isinstance(s["st_shndx"],int)}
            for label,s in sections.items():
                addr,n=SLOTS[key][label]
                data=s.data()
                assert s["sh_addr"]==addr and 0<len(data)<=n,(key,label,len(data))
                blocks[label]=data
    for f in tmp.glob("*.su"):
        for line in f.read_text().splitlines():
            name,n,kind=line.split("\t")
            assert kind=="static" and int(n)<=192
            depth[name.split(":")[-1]]=int(n)
    return blocks,syms,depth


def link(main,peer,llvm,checks,verify_link):
    if not __debug__ or (sha(main),sha(peer))!=PINS:
        raise ValueError("Expected the matched V7.4.2 Slim intermediate")
    verify_link(main,peer,BASE)
    checks.verify(peer)
    with tempfile.TemporaryDirectory() as tmp:
        blocks,sym,depth=compile_all(llvm,Path(tmp))
    assert sym["preview"]["choose_tw"]==0x7a6d90
    assert sym["preview"]["send_and_publish"]==0x7a6b00
    assert sym["reference"]["prepare_pair"]==0x3dfb84
    assert sym["reference"]["pre_shift"]==0x3dfb00 and sym["awb"]["prepare"]==0x3c3f10
    assert sym["awb"]["slot"]==0x3bff70 and sym["awb"]["capture"]==0x3d7ef4
    assert sym["awb"]["publish_awb"]==0x3c2860 and sym["power"]["wake_tick"]==0x3fee50
    assert sym["route"]["route"]==0x213ec0d
    assert sha(main[offset(0x3bcfd8):offset(0x3bd0ac)])=="1d553ab4f48e6f59ebc6dc2a8ee6241c551db7f067833109ad10b2409e97365f"
    a,b=bytearray(main),bytearray(peer)
    info={key:[] for key in SLOTS}
    for key,sections in SLOTS.items():
        for label,(addr,cap) in sections.items():
            pos=offset(addr)
            body=blocks[label]
            buf=b if key=="route" else a
            old=buf[pos:pos+cap]
            assert len(old)==cap
            if label==".route":
                assert old[:20].hex()=="d2f800c0bcf10a0f0cd1d2f804c0bcf1180f07d1" and old[20:]==body[20:]
            elif label==".rows":
                assert body==old
            elif label in (".entry",".stage"):
                assert not any(old[952 if label==".entry" else 528:])
            else:
                assert not any(old),label
            buf[pos:pos+cap]=body.ljust(cap,b"\0")
            info[key].append(dict(name=label,address=hex(addr),file_offset=hex(pos),
                size=len(body),capacity=cap,sha256=sha(body)))
    def replace(pos,expected,word):
        assert struct.unpack_from("<I",main,pos)[0]==expected,hex(pos)
        struct.pack_into("<I",a,pos,word)
    for site,orig,target in ((0x3c0d30,0xd63f0200,0x3d7ef4),(0x3d35a4,0x97ff9fe0,0x3fee50),
                             (0x3d37fc,0x97ff9ca6,0x3c2860)):
        replace(offset(site),orig,0x94000000|(((target-site)//4)&0x3ffffff))
    replace(0x10b0,0xd296f200,0xd2920000)
    replace(0xb0000,0x14000160,0x14000174)
    replace(0xb0024,0xd296f008,0xd2962008)
    for name,at,code in checks.bindings(b):
        if name=="repair":
            b[at:at+len(code)]=code
    checks.verify(b)
    a[STAMP:STAMP+16]=bytes(16)
    a[STAMP:STAMP+16]=sha256(VERSION.encode()+a+b).digest()[:16]
    assert len(a)==len(main) and len(b)==len(peer)
    verify_link(a,b,VERSION)
    return bytes(a),bytes(b),dict(regions=info,symbols=sym,stack=depth)
