// Small ZIP (stored entries) writer; no network or runtime dependency.
var ZipWriter = (() => {
  const table = Array.from({ length: 256 }, (_, n) => { let c = n; for (let i = 0; i < 8; i++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  function crc32(bytes) { let c = 0xffffffff; for (const b of bytes) c = table[(c ^ b) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
  const enc = new TextEncoder();
  function u16(view, offset, value) { view.setUint16(offset, value, true); }
  function u32(view, offset, value) { view.setUint32(offset, value >>> 0, true); }
  function concat(parts) { const out = new Uint8Array(parts.reduce((sum, p) => sum + p.length, 0)); let pos = 0; for (const p of parts) { out.set(p, pos); pos += p.length; } return out; }
  function make(entries) {
    const local = [], central = []; let offset = 0;
    for (const [name, data] of entries) {
      const path = enc.encode(name), bytes = typeof data === 'string' ? enc.encode(data) : data;
      const crc = crc32(bytes), lh = new Uint8Array(30 + path.length), lv = new DataView(lh.buffer);
      u32(lv, 0, 0x04034b50); u16(lv, 4, 20); u16(lv, 6, 0x800); u16(lv, 8, 0);
      u32(lv, 14, crc); u32(lv, 18, bytes.length); u32(lv, 22, bytes.length); u16(lv, 26, path.length); lh.set(path, 30);
      local.push(lh, bytes);
      const ch = new Uint8Array(46 + path.length), cv = new DataView(ch.buffer);
      u32(cv, 0, 0x02014b50); u16(cv, 4, 20); u16(cv, 6, 20); u16(cv, 8, 0x800);
      u32(cv, 16, crc); u32(cv, 20, bytes.length); u32(cv, 24, bytes.length); u16(cv, 28, path.length); u32(cv, 42, offset); ch.set(path, 46);
      central.push(ch); offset += lh.length + bytes.length;
    }
    const cbytes = concat(central), end = new Uint8Array(22), ev = new DataView(end.buffer);
    u32(ev, 0, 0x06054b50); u16(ev, 8, entries.length); u16(ev, 10, entries.length);
    u32(ev, 12, cbytes.length); u32(ev, 16, offset);
    return concat([...local, cbytes, end]);
  }
  return { make };
})();
