"""零依赖 .eext 打包器：生成 logo.png、内联 engine.js、校验 JS 语法并打包为 EasyEDA Pro .eext。"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parent
DIST_DIR = EXT_DIR / "dist"
IMAGES_DIR = EXT_DIR / "images"
IFRAME_DIR = EXT_DIR / "iframe"


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def generate_logo_png(out_path: Path, size: int = 256) -> None:
    """用纯标准库生成清晰的蓝底盾牌+放大镜照妖镜图标 PNG（1:1 正方形）。"""
    rows = bytearray()
    cx, cy = size * 0.5, size * 0.5
    for y in range(size):
        rows.append(0)  # filter type 0
        for x in range(size):
            nx = (x - cx) / (size * 0.5)
            ny = (y - cy) / (size * 0.5)
            # Rounded square background
            rx = max(abs(nx) - 0.62, 0.0)
            ry = max(abs(ny) - 0.62, 0.0)
            rdist = math.hypot(rx, ry)
            if rdist > 0.34:
                rows.extend((0, 0, 0, 0))
                continue

            # Deep PCB blue gradient background
            t = max(0.0, min(1.0, (y / size)))
            r = int(22 + 18 * (1 - t))
            g = int(56 + 44 * (1 - t))
            b = int(128 + 90 * (1 - t))
            a = 255

            # Subtle grid PCB traces
            if (x % 32 == 0 or y % 32 == 0) and abs(nx) < 0.78 and abs(ny) < 0.78:
                r = min(255, r + 14)
                g = min(255, g + 26)
                b = min(255, b + 36)

            # Lens ring (centered slightly up-left)
            lx, ly = nx + 0.06, ny + 0.07
            ld = math.hypot(lx, ly)
            # Handle
            hx = nx - 0.28
            hy = ny - 0.27
            handle_proj = hx * 0.707 + hy * 0.707
            handle_perp = abs(-hx * 0.707 + hy * 0.707)
            if -0.14 <= handle_proj <= 0.30 and handle_perp <= 0.085:
                r, g, b = 248, 250, 252

            # Outer bright ring
            if 0.31 <= ld <= 0.43:
                r, g, b = 248, 250, 252
            elif ld < 0.31:
                # Mirror glass with warm amber diagnostic glow
                r = int(32 + 20 * (1 - ld / 0.31))
                g = int(84 + 36 * (1 - ld / 0.31))
                b = int(164 + 40 * (1 - ld / 0.31))
                # Crosshair + red dot alert inside lens (PCB bug caught!)
                if (abs(lx) < 0.022 and abs(ly) < 0.20) or (abs(ly) < 0.022 and abs(lx) < 0.20):
                    r, g, b = 125, 211, 252
                if math.hypot(lx - 0.09, ly + 0.08) < 0.075:
                    r, g, b = 239, 68, 68
                elif math.hypot(lx - 0.09, ly + 0.08) < 0.115:
                    r, g, b = 251, 191, 36
                if math.hypot(lx + 0.11, ly - 0.09) < 0.06:
                    r, g, b = 52, 211, 153

            rows.extend((r, g, b, a))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    png = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(png)


def _check_js_syntax(js_path: Path) -> None:
    node = shutil.which("node") or (r"D:\node.exe" if Path(r"D:\node.exe").is_file() else None)
    if not node:
        print(f"[WARN] 未找到 node，跳过语法检查: {js_path.name}")
        return
    # dist/index.js uses ESM export; check with --input-type=module or temp copy
    src = js_path.read_text(encoding="utf-8")
    args = [node, "--input-type=module", "--check"] if "export " in src else [node, "--check"]
    if "--input-type=module" in args:
        proc = subprocess.run(args, input=src, capture_output=True, text=True, encoding="utf-8")
    else:
        proc = subprocess.run([*args, str(js_path)], capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"JS 语法错误 ({js_path.name}):\n{proc.stderr}")
    print(f"[OK] JS 语法通过: {js_path.name}")


def build_eext() -> Path:
    import zipfile

    manifest_path = EXT_DIR / "extension.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    name = manifest["name"]
    version = manifest["version"]

    logo_path = IMAGES_DIR / "logo.png"
    generate_logo_png(logo_path, size=256)
    print(f"[OK] 生成图标: {logo_path} ({logo_path.stat().st_size} B)")

    entry_js = DIST_DIR / "index.js"
    engine_js = IFRAME_DIR / "engine.js"
    html_tpl = IFRAME_DIR / "index.html"
    readme_md = EXT_DIR / "README.md"
    changelog_md = EXT_DIR / "CHANGELOG.md"

    for p in (entry_js, engine_js, html_tpl, readme_md):
        if not p.is_file():
            raise FileNotFoundError(f"缺少必要文件: {p}")

    _check_js_syntax(entry_js)
    _check_js_syntax(engine_js)

    # Inline engine.js directly into iframe/index.html inside the .eext so IndexedDB never hits relative path 404s
    marker = "/* __INLINE_ENGINE_JS__ */"
    html_text = html_tpl.read_text(encoding="utf-8")
    if marker not in html_text:
        raise RuntimeError(f"iframe/index.html 缺少内联标记: {marker}")
    engine_code = engine_js.read_text(encoding="utf-8").replace("</script>", "<\\/script>")
    bundled_html = html_text.replace(marker, engine_code)

    out_eext = DIST_DIR / f"{name}_v{version}.eext"
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_eext, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(manifest_path, "extension.json")
        zf.write(entry_js, "dist/index.js")
        zf.writestr("iframe/index.html", bundled_html.encode("utf-8"))
        zf.write(logo_path, "images/logo.png")
        zf.write(readme_md, "README.md")
        if changelog_md.is_file():
            zf.write(changelog_md, "CHANGELOG.md")

    print(f"[OK] 已生成扩展包: {out_eext} ({out_eext.stat().st_size} B)")
    return out_eext


if __name__ == "__main__":
    build_eext()
