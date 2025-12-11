import argparse
import subprocess
from pathlib import Path


def collect_pairs(root, min_wgl=64, min_jpg=1024):
    root = Path(root)
    pairs = []
    for wgl in root.rglob("*.wgl"):
        jpg = wgl.with_suffix(".jpg")
        if not jpg.exists():
            continue
        if wgl.stat().st_size < min_wgl:
            continue
        if jpg.stat().st_size < min_jpg:
            continue
        pairs.append((wgl, jpg))
    return pairs


def convert_pair(wgl, jpg, uv_scale, flip_v):
    obj = wgl.with_suffix(".obj")
    cmd = [
        sys.executable,
        str(Path(__file__).parent / "convert_wgl_to_obj.py"),
        str(wgl),
        str(obj),
        str(jpg),
    ]
    # convert_wgl_to_obj 기본은 flip_v=True. 요청이 flip_v=False일 때만 --no-flip-v 전달.
    if not flip_v:
        cmd.append("--no-flip-v")
    if uv_scale:
        cmd += ["--uv-scale", str(uv_scale)]
    print(" ".join(cmd))
    subprocess.run(cmd, check=False)


def main():
    ap = argparse.ArgumentParser(description="Batch convert wgl+jpg pairs to obj")
    ap.add_argument("root", nargs="?", default="smap_tiles", help="scan root dir")
    ap.add_argument("--uv-scale", type=float, default=None, help="override uv scale")
    ap.add_argument(
        "--flip-v",
        action="store_true",
        help="flip V (기본: 플립 끔, Rhino 등에서 거꾸로 나오면 사용)",
    )
    ap.add_argument("--min-wgl", type=int, default=64, help="skip tiny wgl")
    ap.add_argument("--min-jpg", type=int, default=1024, help="skip tiny jpg")
    ap.add_argument("--single", type=str, help="convert single jpg file (auto-find wgl pair)")
    args = ap.parse_args()

    if args.single:
        # 단일 파일 변환 모드
        jpg_path = Path(args.single)
        if not jpg_path.exists():
            print(f"Error: {jpg_path} not found")
            return
        wgl_path = jpg_path.with_suffix(".wgl")
        if not wgl_path.exists():
            print(f"Error: paired wgl file {wgl_path} not found")
            return
        convert_pair(wgl_path, jpg_path, args.uv_scale, args.flip_v)
    else:
        # 일괄 변환 모드
        pairs = collect_pairs(args.root, args.min_wgl, args.min_jpg)
        print(f"found {len(pairs)} pairs")
        for wgl, jpg in pairs:
            convert_pair(wgl, jpg, args.uv_scale, args.flip_v)


if __name__ == "__main__":
    import sys

    main()


