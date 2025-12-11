import argparse
import struct
import sys
from pathlib import Path


def read_u16(data, offset, count):
    end = offset + 2 * count
    return struct.unpack_from(f"<{count}H", data, offset), end


def read_u32(data, offset, count):
    end = offset + 4 * count
    return struct.unpack_from(f"<{count}I", data, offset), end


def read_f64(data, offset, count):
    end = offset + 8 * count
    return struct.unpack_from(f"<{count}d", data, offset), end


def parse_wgl(path):
    """
    Parse S-Map .wgl (custom) into a list of parts containing vertices/uvs/indices.
    Geometry layout (per vertex, stride=10 bytes):
      0-1: ix (uint16), 2-3: iy (uint16), 4-5: iz (uint16), 6-7: iu (uint16), 8-9: iv (uint16)
    Positions are normalized by /65535 and scaled/translated by tilematrix (4x4 diag matrix).
    """
    data = Path(path).read_bytes()
    off = 0

    (magic, flags), off = read_u16(data, off, 2)
    off += 4  # skip reserved
    if magic != 19261 or (flags & 0x3000) == 0:
        raise ValueError("Not a valid WGL mesh or unsupported flags")

    mat_vals, off = read_f64(data, off, 6)
    # 4x4 matrix (diag + translation)
    tilemat = [1.0] * 16
    tilemat[0], tilemat[5], tilemat[10] = mat_vals[3], mat_vals[4], mat_vals[5]
    tilemat[12], tilemat[13], tilemat[14] = mat_vals[0], mat_vals[1], mat_vals[2]

    header_u16, off = read_u16(data, off, 4)
    part_count = header_u16[3]

    parts = []
    tex = None  # embedded texture info

    for _ in range(part_count):
        (bd, bc, ag), off = read_u32(data, off, 3)
        (Yb, off) = (memoryview(data)[off : off + 4 * ag], off + 4 * ag)
        (U, off) = (memoryview(data)[off : off + 2 * bc], off + 2 * bc)
        (V, off) = (memoryview(data)[off : off + 2 * bd], off + 2 * bd)

        # align to 4 bytes
        pad = (4 - ((2 * bd + 2 * bc) % 4)) % 4
        off += pad

        parts.append(
            {
                "bd": bd,
                "bc": bc,
                "Yb": Yb,
                "U": U,
                "V": V,
            }
        )

    # embedded texture payload
    if (flags & 0xF) != 0 and flags >= 8192:
        width, height = struct.unpack_from("<HH", data, off)
        off += 4
        (tex_len,), off = read_u32(data, off, 1)
        tex_bytes = memoryview(data)[off : off + tex_len]
        off += tex_len
        tex = {"width": width, "height": height, "fmt": (flags & 0xF), "data": bytes(tex_bytes)}

    return flags, tilemat, parts, tex


def _decode_dxt1(width, height, data):
    # data length should be width*height/2
    out = bytearray(width * height * 4)
    idx = 0
    for y0 in range(0, height, 4):
        for x0 in range(0, width, 4):
            c0 = data[idx] | (data[idx + 1] << 8)
            c1 = data[idx + 2] | (data[idx + 3] << 8)
            idx += 4
            # expand colors
            def expand(c):
                r = ((c >> 11) & 31) * 255 // 31
                g = ((c >> 5) & 63) * 255 // 63
                b = (c & 31) * 255 // 31
                return r, g, b

            col = [expand(c0), expand(c1), None, None]
            if c0 > c1:
                col[2] = tuple((2 * col[0][i] + col[1][i]) // 3 for i in range(3))
                col[3] = tuple((col[0][i] + 2 * col[1][i]) // 3 for i in range(3))
            else:
                col[2] = tuple((col[0][i] + col[1][i]) // 2 for i in range(3))
                col[3] = (0, 0, 0)

            # indices
            mask = struct.unpack_from("<I", data, idx)[0]
            idx += 4
            for py in range(4):
                for px in range(4):
                    if x0 + px >= width or y0 + py >= height:
                        continue
                    ci = (mask >> (2 * (4 * py + px))) & 3
                    r, g, b = col[ci]
                    o = ((y0 + py) * width + (x0 + px)) * 4
                    out[o:o+4] = bytes((r, g, b, 255 if not (c0 <= c1 and ci == 3) else 0))
    return bytes(out)


def _decode_dxt5(width, height, data):
    out = bytearray(width * height * 4)
    idx = 0
    for y0 in range(0, height, 4):
        for x0 in range(0, width, 4):
            a0 = data[idx]
            a1 = data[idx + 1]
            idx += 2
            alpha_mask = data[idx:idx + 6]
            idx += 6
            am = 0
            for i in range(6):
                am |= alpha_mask[i] << (8 * i)
            alpha_lut = [0] * 8
            alpha_lut[0] = a0
            alpha_lut[1] = a1
            if a0 > a1:
                for i in range(2, 8):
                    alpha_lut[i] = ((8 - i) * a0 + (i - 1) * a1) // 7
            else:
                for i in range(2, 6):
                    alpha_lut[i] = ((6 - i) * a0 + (i - 1) * a1) // 5
                alpha_lut[6] = 0
                alpha_lut[7] = 255

            c0 = data[idx] | (data[idx + 1] << 8)
            c1 = data[idx + 2] | (data[idx + 3] << 8)
            idx += 4
            def expand(c):
                r = ((c >> 11) & 31) * 255 // 31
                g = ((c >> 5) & 63) * 255 // 63
                b = (c & 31) * 255 // 31
                return r, g, b

            col = [expand(c0), expand(c1), None, None]
            col[2] = tuple((2 * col[0][i] + col[1][i]) // 3 for i in range(3))
            col[3] = tuple((col[0][i] + 2 * col[1][i]) // 3 for i in range(3))

            mask = struct.unpack_from("<I", data, idx)[0]
            idx += 4
            for py in range(4):
                for px in range(4):
                    if x0 + px >= width or y0 + py >= height:
                        continue
                    ci = (mask >> (2 * (4 * py + px))) & 3
                    ai = (am >> (3 * (4 * py + px))) & 7
                    r, g, b = col[ci]
                    a = alpha_lut[ai]
                    o = ((y0 + py) * width + (x0 + px)) * 4
                    out[o:o+4] = bytes((r, g, b, a))
    return bytes(out)


def decode_embedded_to_tga(tex, out_path):
    fmt = tex["fmt"]
    w = tex["width"]
    h = tex["height"]
    raw = tex["data"]
    if fmt == 1:
        rgba = _decode_dxt1(w, h, raw)
    elif fmt == 5:
        rgba = _decode_dxt5(w, h, raw)
    else:
        raise ValueError(f"Unsupported embedded texture format code={fmt}")

    # write uncompressed TGA (BGRA)
    tga = bytearray()
    tga += struct.pack("<BBB", 0, 0, 2)  # no ID, no color map, uncompressed true-color
    tga += struct.pack("<HH", 0, 0)      # color map origin/length
    tga += struct.pack("<BB", 0, 0)      # color map depth, x-origin
    tga += struct.pack("<HH", 0, 0)      # y-origin
    tga += struct.pack("<HH", w, h)
    tga += struct.pack("<BB", 32, 0x28)  # 32 bits, top-left origin
    # convert RGBA to BGRA
    for i in range(0, len(rgba), 4):
        r, g, b, a = rgba[i:i+4]
        tga += bytes((b, g, r, a))
    Path(out_path).write_bytes(tga)


def export_obj(flags, tilemat, parts, out_obj, out_mtl=None, tex_name=None, embedded_png=None, uv_scale=65534.0, flip_v=True):
    sx, sy, sz = tilemat[0], tilemat[5], tilemat[10]
    tx, ty, tz = tilemat[12], tilemat[13], tilemat[14]

    obj_lines = []
    mtl_lines = []
    if out_mtl and (tex_name or embedded_png):
        obj_lines.append(f"mtllib {Path(out_mtl).name}")
        obj_lines.append(f"usemtl tex")
        mtl_lines.append("newmtl tex")
        mtl_lines.append("Kd 1 1 1")
        if tex_name:
            mtl_lines.append(f"map_Kd {tex_name}")
        elif embedded_png:
            mtl_lines.append(f"map_Kd {embedded_png}")

    v_offset = 1
    for part_idx, part in enumerate(parts):
        bd, bc = part["bd"], part["bc"]
        V = part["V"]
        U = part["U"]

        vert_count = bd // 5  # Bd = 5 * vertex_count
        stride = 10  # bytes per vertex (5 uint16)
        if len(V) < vert_count * stride:
            raise ValueError(f"V buffer too small: len={len(V)}, need={vert_count*stride}")

        for i in range(vert_count):
            base = i * stride
            ix, iy, iz, iu, iv = struct.unpack_from("<HHHHH", V, base)
            x = tx + (ix / 65535.0) * sx
            y = ty + (iy / 65535.0) * sy
            z = tz + (iz / 65535.0) * sz
            u = iu / uv_scale
            v_raw = iv / uv_scale
            v = 1.0 - v_raw if flip_v else v_raw  # flip V by default
            obj_lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
            obj_lines.append(f"vt {u:.6f} {v:.6f}")

        idxs = struct.unpack_from(f"<{bc}H", U, 0)
        for i in range(0, bc, 3):
            a, b, c = idxs[i], idxs[i + 1], idxs[i + 2]
            # OBJ is 1-based; vt aligns with v
            obj_lines.append(
                f"f {v_offset + a}/{v_offset + a} {v_offset + b}/{v_offset + b} {v_offset + c}/{v_offset + c}"
            )
        v_offset += bd

    Path(out_obj).write_text("\n".join(obj_lines), encoding="utf-8")
    if out_mtl and mtl_lines:
        Path(out_mtl).write_text("\n".join(mtl_lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Convert S-Map .wgl to .obj/.mtl")
    ap.add_argument("input", help="input .wgl")
    ap.add_argument("output", help="output .obj")
    ap.add_argument("texture", nargs="?", help="external texture (jpg/png). If omitted and embedded texture exists, it will be extracted.")
    ap.add_argument("--uv-scale", type=float, default=65534.0, help="UV divisor (default 65534.0). Try 65535 if 텍스처 어긋남")
    ap.add_argument("--no-flip-v", action="store_true", help="Do not flip V (default flips V).")
    args = ap.parse_args()

    inp = Path(args.input)
    out_obj = Path(args.output)
    tex = Path(args.texture) if args.texture else None

    flags, tilemat, parts, embedded = parse_wgl(inp)
    out_mtl = None
    tex_name = None
    embedded_tex_name = None
    if tex:
        out_mtl = out_obj.with_suffix(".mtl")
        tex_name = tex.name
    elif embedded:
        out_mtl = out_obj.with_suffix(".mtl")
        embedded_tex_name = out_obj.with_suffix(".tga").name
        decode_embedded_to_tga(embedded, out_obj.with_suffix(".tga"))

    export_obj(
        flags,
        tilemat,
        parts,
        out_obj,
        out_mtl,
        tex_name,
        embedded_tex_name,
        uv_scale=args.uv_scale,
        flip_v=not args.no_flip_v,
    )
    print(f"wrote {out_obj}")
    if out_mtl:
        print(f"wrote {out_mtl} (map_Kd -> {tex_name})")


if __name__ == "__main__":
    main()

