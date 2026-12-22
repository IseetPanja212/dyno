// Graphics cards with their makers' published memory bandwidth, and detection of
// the visitor's card from the name the browser reports through WebGL.

export const GPUS = [
  ['RTX 5090 Laptop (24 GB)', 24, 896], ['RTX 5080 Laptop (16 GB)', 16, 896], ['RTX 5070 Ti Laptop (12 GB)', 12, 672],
  ['RTX 5070 Laptop (8 GB)', 8, 384], ['RTX 5060 Laptop (8 GB)', 8, 384],
  ['RTX 4090 Laptop (16 GB)', 16, 576], ['RTX 4080 Laptop (12 GB)', 12, 432], ['RTX 4070 Laptop (8 GB)', 8, 256],
  ['RTX 4060 Laptop (8 GB)', 8, 256], ['RTX 4050 Laptop (6 GB)', 6, 192], ['RTX 3060 Laptop (6 GB)', 6, 336],
  ['RTX 5090 (32 GB)', 32, 1792], ['RTX 5080 (16 GB)', 16, 960], ['RTX 5070 Ti (16 GB)', 16, 896], ['RTX 5070 (12 GB)', 12, 672],
  ['RTX 4090 (24 GB)', 24, 1008], ['RTX 4080 (16 GB)', 16, 717], ['RTX 4070 Ti (12 GB)', 12, 504], ['RTX 4070 (12 GB)', 12, 504],
  ['RTX 4060 (8 GB)', 8, 272], ['RTX 3090 (24 GB)', 24, 936], ['RTX 3080 (10 GB)', 10, 760], ['RTX 3070 (8 GB)', 8, 448], ['RTX 3060 (12 GB)', 12, 360],
  ['No graphics card (CPU only)', 0, 1], ['Other (type your own)', null, null]
];

// "ANGLE (NVIDIA, NVIDIA GeForce RTX 5070 Ti Laptop GPU (0x00002F58) Direct3D11 vs_5_0 ps_5_0, D3D11)" -> preset index
export function matchGpu(renderer) {
  const r = String(renderer || '');
  const m = /RTX\s*(\d{4})\s*(Ti)?/i.exec(r);
  if (!m) return -1;
  if (/\d\s*(Ti\s*)?SUPER/i.test(r)) return -1; // a different card from the plain one, and not in the list
  const laptop = /laptop|mobile|max-q/i.test(r);
  const want = `RTX ${m[1]}${m[2] ? ' Ti' : ''}${laptop ? ' Laptop' : ''} (`;
  return GPUS.findIndex(g => g[0].startsWith(want));
}

// Friendly name, e.g. "NVIDIA GeForce RTX 5070 Ti Laptop GPU"
export function cleanName(renderer) {
  const r = String(renderer || '');
  const angle = /ANGLE \([^,]+,\s*([^,(]+?)\s*(?:\(0x[0-9a-f]+\))?\s*(?:Direct3D|OpenGL|Vulkan|Metal|,|$)/i.exec(r);
  return (angle ? angle[1] : r).trim();
}

export function detectRenderer() {
  try {
    const gl = document.createElement('canvas').getContext('webgl');
    if (!gl) return '';
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    return ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  } catch { return ''; }
}
