"""
transony -- bake a chart-free Sony -> Canon look into single self-contained DNGs.

Each Sony raw becomes one linear DNG that opens in Lightroom already
Canon-styled (no preset) and stays editable as raw.

Run with UV (from inside the transony/ folder):
    uv run main.py bake input/ baked/           # a folder of .ARW, or one file
    uv run main.py bake input/ baked/ --jobs 4  # process 4 files at once
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import bake


def _default_jobs() -> int:
    """Pick a safe parallelism from cores and RAM (~2.5 GB per 60 MP job)."""
    cpu = os.cpu_count() or 2
    try:
        ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024 ** 3)
    except (ValueError, OSError, AttributeError):
        ram_gb = 8.0
    return max(1, min(cpu // 2 or 1, int(ram_gb // 3) or 1, 6))


def _bake_worker(task):
    """Bake one file. Top-level so it's picklable for multiprocessing (macOS spawn)."""
    raw_path, out_dir = task
    try:
        dng = bake.bake_file(raw_path, out_dir)
        return (Path(raw_path).name, True, Path(dng).name)
    except Exception as e:  # keep the batch going; report which file failed
        return (Path(raw_path).name, False, str(e))


def _draw_bar(done: int, total: int, label: str, width: int = 30) -> None:
    filled = int(done * width / total) if total else width
    bar = "#" * filled + "-" * (width - filled)
    pct = int(done * 100 / total) if total else 100
    sys.stdout.write(f"\r[{bar}] {pct:3d}% ({done}/{total}) {label[:30]:<30}")
    sys.stdout.flush()


def cmd_bake(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    if in_path.is_dir():
        raws = sorted(p for p in in_path.iterdir() if p.suffix.lower() == ".arw")
    elif in_path.exists():
        raws = [in_path]
    else:
        print(f"error: no such file/dir: {in_path}", file=sys.stderr)
        return 1
    if not raws:
        print(f"No .ARW files found in {in_path}", file=sys.stderr)
        return 1

    total = len(raws)
    jobs = max(1, min(args.jobs or _default_jobs(), total))
    tasks = [(str(r), args.output) for r in raws]
    print(f"Baking {total} file(s) -> {args.output}  ({jobs} at a time)")

    done = failed = 0
    _draw_bar(0, total, "starting ...")
    if jobs > 1 and total > 1:
        from multiprocessing import Pool
        with Pool(jobs) as pool:
            for name, ok, info in pool.imap_unordered(_bake_worker, tasks):
                done += 1
                if not ok:
                    failed += 1
                    sys.stdout.write("\r\033[K")  # clear line before the error
                    print(f"  ! failed: {name}: {info}")
                _draw_bar(done, total, name)
    else:
        for t in tasks:
            name, ok, info = _bake_worker(t)
            done += 1
            if not ok:
                failed += 1
                sys.stdout.write("\r\033[K")
                print(f"  ! failed: {name}: {info}")
            _draw_bar(done, total, name)

    print("\n")
    if failed:
        print(f"Finished with {failed} failure(s). {total - failed}/{total} DNG(s) in: {args.output}")
        return 1
    print(f"Done. {total} DNG(s) in: {args.output}")
    print("Import the .dng files into Lightroom -- Canon-styled on open, editable as raw.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="transony", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    bk = sub.add_parser("bake", help="bake the look into linear DNGs")
    bk.add_argument("input", help="an .ARW file or a folder of them")
    bk.add_argument("output", help="output folder")
    bk.add_argument("-j", "--jobs", type=int, default=0,
                    help="files to process in parallel (default: auto from cores/RAM)")
    bk.set_defaults(func=cmd_bake)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
