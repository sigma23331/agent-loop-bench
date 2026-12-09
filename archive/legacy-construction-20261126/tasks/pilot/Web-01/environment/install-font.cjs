// Build-time dependency bootstrap. Debian bookworm package, verified by SHA256.
const fs = require('node:fs');
const crypto = require('node:crypto');
const url = 'https://deb.debian.org/debian/pool/main/f/fonts-noto-cjk/fonts-noto-cjk_20220127+repack1-1_all.deb';
const size = 56547048;
async function main() {
  const chunks = [];
  for (let start = 0; start < size; start += 8 * 1024 * 1024) {
    const end = Math.min(size - 1, start + 8 * 1024 * 1024 - 1);
    let last;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const res = await fetch(url, {headers: {Range: `bytes=${start}-${end}`}, signal: AbortSignal.timeout(30000)});
        if (res.status !== 206 || res.headers.get('content-range') !== `bytes ${start}-${end}/${size}`) {
          await res.body?.cancel();
          throw new Error(`Unexpected font range response: ${res.status} ${res.headers.get('content-range')}`);
        }
        const bytes = Buffer.from(await res.arrayBuffer());
        if (bytes.length !== end - start + 1) throw new Error('Incomplete font chunk');
        chunks.push(bytes);
        last = null;
        break;
      } catch (e) { last = e; }
    }
    if (last) throw last;
    console.log(`Verified transport range ${start}-${end}`);
  }
  const bytes = Buffer.concat(chunks);
  if (crypto.createHash('sha256').update(bytes).digest('hex') !== '4a2515eb6db3978b897fef9709ed0d2b1f4c6c4df4d83d6c4ef65f71f1b1f502') throw new Error('Font SHA256 mismatch');
  fs.writeFileSync('/tmp/fonts-noto-cjk.deb', bytes);
}
main().catch(e => { console.error(e); process.exitCode = 1; });
