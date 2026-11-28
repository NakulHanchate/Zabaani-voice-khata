"""Automated tests for UPI QR encoding/decoding, SVG output, and modal accessibility (Task 1)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.whatsapp import build_upi_payment_url

ROOT = Path(__file__).resolve().parent.parent

# ISO-18004 alignment pattern centers for QR versions 1-10
_ALIGNMENT_CENTERS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}


_RS_DATA_BLOCKS_M = {
    1: [16],
    2: [28],
    3: [44],
    4: [32, 32],
    5: [43, 43],
    6: [27, 27, 27, 27],
    7: [31, 31, 31, 31],
    8: [38, 38, 39, 39],
    9: [36, 36, 36, 37, 37],
    10: [43, 43, 43, 43, 44],
}


def _decode_svg_byte_mode(view_size: int, path_d: str) -> str:
    """Independently decode a rendered Byte-mode QR SVG path back to its UTF-8 string."""
    quiet = 4
    size = view_size - quiet * 2
    assert size >= 21 and (size - 17) % 4 == 0
    version = (size - 17) // 4

    mod = [[0] * size for _ in range(size)]
    for col_s, row_s in re.findall(r"M(\d+),(\d+)h1v1h-1z", path_d):
        c = int(col_s) - quiet
        r = int(row_s) - quiet
        if 0 <= r < size and 0 <= c < size:
            mod[r][c] = 1

    # Sanity-check finder cores & dark module
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(7):
            for dc in range(7):
                expected = int(dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                assert mod[r0 + dr][c0 + dc] == expected
    assert mod[size - 8][8] == 1

    # Read 15-bit format info from top-left strips and unmask with 0x5412
    fmt_bits = 0
    for c in (0, 1, 2, 3, 4, 5, 7, 8):
        fmt_bits = (fmt_bits << 1) | mod[8][c]
    for r in (7, 5, 4, 3, 2, 1, 0):
        fmt_bits = (fmt_bits << 1) | mod[r][8]
    fmt_unmasked = fmt_bits ^ 0x5412
    mask_id = (fmt_unmasked >> 10) & 0x7

    # Mark function/reserved modules (finders+sep -> alignment -> timing -> format -> version>=7)
    reserved = [[False] * size for _ in range(size)]
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                if 0 <= r0 + dr < size and 0 <= c0 + dc < size:
                    reserved[r0 + dr][c0 + dc] = True
    centers = _ALIGNMENT_CENTERS[version]
    for r in centers:
        for c in centers:
            if not reserved[r][c]:
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        reserved[r + dr][c + dc] = True
    for i in range(size):
        reserved[6][i] = True
        reserved[i][6] = True
    for i in range(9):
        reserved[8][i] = True
        reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True
    if version >= 7:
        for i in range(6):
            for j in range(size - 11, size - 8):
                reserved[i][j] = True
                reserved[j][i] = True

    def _masked(r: int, c: int) -> bool:
        if mask_id == 0:
            return (r + c) % 2 == 0
        if mask_id == 1:
            return r % 2 == 0
        if mask_id == 2:
            return c % 3 == 0
        if mask_id == 3:
            return (r + c) % 3 == 0
        if mask_id == 4:
            return (r // 2 + c // 3) % 2 == 0
        if mask_id == 5:
            return (r * c) % 2 + (r * c) % 3 == 0
        if mask_id == 6:
            return ((r * c) % 2 + (r * c) % 3) % 2 == 0
        return ((r + c) % 2 + (r * c) % 3) % 2 == 0

    bits: list[int] = []
    upward = True
    right = size - 1
    while right >= 1:
        if right == 6:
            right -= 1
        for step in range(size):
            r = size - 1 - step if upward else step
            for dx in (0, 1):
                c = right - dx
                if reserved[r][c]:
                    continue
                val = mod[r][c] ^ (1 if _masked(r, c) else 0)
                bits.append(val)
        right -= 2
        upward = not upward

    codewords = [
        int("".join(str(b) for b in bits[i * 8 : (i + 1) * 8]), 2)
        for i in range(len(bits) // 8)
    ]
    block_lens = _RS_DATA_BLOCKS_M[version]
    blocks: list[list[int]] = [[] for _ in block_lens]
    pos = 0
    for i in range(max(block_lens)):
        for b_idx, blen in enumerate(block_lens):
            if i < blen:
                blocks[b_idx].append(codewords[pos])
                pos += 1
    data_bytes = [b for blk in blocks for b in blk]
    data_bits = [(byte >> (7 - k)) & 1 for byte in data_bytes for k in range(8)]

    def _read_bits(idx: int, n: int) -> int:
        out = 0
        for i in range(n):
            out = (out << 1) | data_bits[idx + i]
        return out

    mode = _read_bits(0, 4)
    assert mode == 0b0100, f"Expected Byte mode 4, got {mode}"
    len_bits = 8 if version <= 9 else 16
    count = _read_bits(4, len_bits)
    start = 4 + len_bits
    raw = bytes(_read_bits(start + i * 8, 8) for i in range(count))
    return raw.decode("utf-8")


def test_upi_qr_svg_renders_and_decodes_exact_urls(client: TestClient) -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js is required to test static/qr.js"

    samples = [
        (1.0, "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=1&cu=INR"),
        (125.5, "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=125.50&cu=INR"),
        (99999.0, "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=99999&cu=INR"),
    ]
    for amount, expected_url in samples:
        assert build_upi_payment_url(amount) == expected_url

    payloads = [url for _, url in samples] + [
        "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=125.5&cu=INR",
        "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=99999&cu=INR&tn=Ramesh%20Khata%20Balance&tr=ZAB-123456",
        build_upi_payment_url(425.0, tn="Priya Udhaar Khata", tr="ZAB-99"),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        (tmp / "vendor").mkdir()
        (tmp / "vendor" / "qrcode.mjs").write_text(
            (ROOT / "static" / "vendor" / "qrcode.mjs").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (tmp / "vendor" / "qrcode_UTF8.mjs").write_text(
            (ROOT / "static" / "vendor" / "qrcode_UTF8.mjs").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        qr_mjs = tmp / "qr.mjs"
        qr_mjs.write_text((ROOT / "static" / "qr.js").read_text(encoding="utf-8"), encoding="utf-8")

        script = f"""
import {{ createQrSvgElement }} from {json.dumps(qr_mjs.as_uri())};
globalThis.document = {{
  createElementNS(ns, tag) {{
    const attrs = {{}};
    const children = [];
    return {{
      tagName: tag,
      attrs,
      children,
      setAttribute(k, v) {{ attrs[k] = v; }},
      appendChild(c) {{ children.push(c); }},
    }};
  }},
}};
const payloads = {json.dumps(payloads)};
const out = payloads.map((p, idx) => {{
  const svg = createQrSvgElement(p, `UPI QR ${{idx}}`);
  return {{
    url: p,
    role: svg.attrs.role,
    ariaLabel: svg.attrs["aria-label"],
    viewBox: svg.attrs.viewBox,
    d: svg.children[1].attrs.d,
  }};
}});
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(
            [node_bin, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"Node QR render failed: {proc.stderr}"
        rendered = json.loads(proc.stdout)
        for item in rendered:
            assert item["role"] == "img"
            assert item["ariaLabel"].startswith("UPI QR")
            vb_parts = [int(x) for x in item["viewBox"].split()]
            assert len(vb_parts) == 4 and vb_parts[2] == vb_parts[3]
            decoded = _decode_svg_byte_mode(vb_parts[2], item["d"])
            assert decoded == item["url"]

    # Verify QR modal markup and keyboard accessibility attributes in index.html
    html = client.get("/").text
    assert 'id="upi-qr-dialog"' in html
    assert 'aria-labelledby="upi-qr-dialog-title"' in html
    assert 'id="close-upi-dialog-x"' in html
    assert "autofocus" in html
