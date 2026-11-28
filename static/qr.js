/* QR Code SVG generator backed by vetted MIT qrcode-generator (ISO-18004, Versions 1-40). */

import qrcode from './vendor/qrcode.mjs';
import { stringToBytes as utf8StringToBytes } from './vendor/qrcode_UTF8.mjs';

qrcode.stringToBytes = utf8StringToBytes;

export function generateQrMatrix(text) {
  const qr = qrcode(0, 'M');
  qr.addData(String(text), 'Byte');
  qr.make();
  const size = qr.getModuleCount();
  const modules = Array.from({ length: size }, (_, r) => {
    const row = new Int8Array(size);
    for (let c = 0; c < size; c += 1) {
      row[c] = qr.isDark(r, c) ? 1 : 0;
    }
    return row;
  });
  return { size, modules };
}

export function createQrSvgElement(text, label = 'UPI Payment QR Code') {
  const { size, modules } = generateQrMatrix(text);
  const quiet = 4;
  const viewSize = size + quiet * 2;
  const ns = 'http://www.w3.org/2000/svg';

  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${viewSize} ${viewSize}`);
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', label);
  svg.setAttribute('class', 'w-56 h-56 mx-auto rounded-2xl border border-stone-300 bg-white p-1');

  const bg = document.createElementNS(ns, 'rect');
  bg.setAttribute('width', String(viewSize));
  bg.setAttribute('height', String(viewSize));
  bg.setAttribute('fill', '#ffffff');
  svg.appendChild(bg);

  let d = '';
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (modules[r][c] === 1) {
        d += `M${c + quiet},${r + quiet}h1v1h-1z`;
      }
    }
  }

  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', d);
  path.setAttribute('fill', '#18181b');
  svg.appendChild(path);

  return svg;
}
