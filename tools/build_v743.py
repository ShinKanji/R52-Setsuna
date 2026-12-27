"""Build the complete V7.4.3 card kit from source, using a verified local FW132 input."""

import argparse
import json
from pathlib import Path
import sys
import tempfile
import zipfile

if __package__:
    from . import build_v731 as stages
    from .verify_v743 import verify
else:
    import build_v731 as stages
    from verify_v743 import verify

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ARCHIVE = "R52_V7_4_3_FW132.zip"


def package(module, intermediate, out, llvm):
    from project.v741.link import link as previous_link, sha, verify_link
    from project.v742.link import link, add_sounds
    from project.v743.link import link as update
    from project.release_slim import s1_checks
    VERSION = "V7.4.3-Slim"
    prior = json.loads((ROOT / "release/V7.4.1.json").read_bytes())

    expected = json.loads((ROOT / "release/V7.4.3.json").read_bytes())
    if expected["runtime"] != VERSION or expected["package"] != ARCHIVE:
        raise ValueError("Unexpected V7.4.3 manifest")
    with zipfile.ZipFile(intermediate / stages.ARCHIVE) as base:
        entries = base.infolist()
        payload = {item.filename: base.read(item) for item in entries}
    if len(entries) != len(payload) or set(payload) != set(prior["files"]) | set(
        prior["empty_directories"]
    ):
        raise ValueError("Intermediate card layout mismatch")
    # The menu layout comes from this build, before the Slim stages.
    catalog = json.loads((module / "build.json").read_bytes())
    main, peer, changes = previous_link(payload["AUTOEXEC.BIN"], payload["S1_AUTOEXEC.BIN"], catalog, llvm)
    pins = {name:prior["files"][name] for name in ("AUTOEXEC.BIN","S1_AUTOEXEC.BIN")}
    main, bank, menu = link(main, peer, catalog, llvm, out, "V7.4.2-Slim", pins, verify_link)
    main, peer, changes["dgo"] = update(main, peer, llvm, s1_checks, verify_link)
    changes["sound_menu"] = menu
    entries = [item for item in entries if not item.is_dir()]
    del payload["CFG/SOUND/"]
    add_sounds(payload, entries)
    payload.update({"AUTOEXEC.BIN": main, "S1_AUTOEXEC.BIN": peer})
    files = {name: sha(data) for name, data in payload.items() if not name.endswith("/")}
    if files != expected["files"]:
        raise ValueError("Built card contents differ from V7.4.3")
    archive = out / ARCHIVE
    with zipfile.ZipFile(archive, "x") as kit:
        for item in entries:
            kit.writestr(item, payload[item.filename], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    verify(archive, contents_only=True)
    for name, data in payload.items():
        target = out / "card-root" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith("/"):
            target.mkdir(exist_ok=True)
        else:
            target.write_bytes(data)
    digest = sha(archive.read_bytes())
    meta = dict(expected, package_sha256=digest, package_bytes=archive.stat().st_size)
    report = dict(
        runtime=VERSION,
        files={n: files[n] for n in ("AUTOEXEC.BIN", "S1_AUTOEXEC.BIN")},
        stamp=main[0x178030:0x178040].hex(),
        changes=changes,
    )
    for filename, content in [("manifest.json", meta), ("slim.json", report)]:
        (out / filename).write_text(
            json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    (out / "SHA256SUMS.txt").write_text(digest + "  " + ARCHIVE + "\n", encoding="ascii", newline="\n")
    print(VERSION, archive, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", type=stages.path, help="FW132 directory, FIR or verified cache")
    parser.add_argument("--main-image", type=stages.path, help="Legacy Main segment, requires --diva-image")
    parser.add_argument("--diva-image", type=stages.path, help="Legacy Diva segment, requires --main-image")
    for name in ("zig", "llvm", "out"):
        parser.add_argument("--" + name, required=True, type=stages.path)
    args = parser.parse_args()
    if not __debug__ or args.out.exists():
        parser.error("Use a new output directory and enable Python assertions.")
    if args.main_image or args.diva_image:
        if args.firmware or not (args.main_image and args.diva_image):
            parser.error("Use --firmware or both --main-image and --diva-image.")
    else:
        try:
            args.main_image = args.diva_image = stages.prepare(args.firmware)
        except (OSError, ValueError, EOFError) as exc:
            parser.error(str(exc))
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="v743-", dir=args.out) as temporary:
        work = Path(temporary)
        module = stages.compile_pair(args, work)
        intermediate = work / "slim-before-741"
        intermediate.mkdir()
        stages.package(module, intermediate, args.llvm)
        package(module, intermediate, args.out, args.llvm)


if __name__ == "__main__":
    main()
