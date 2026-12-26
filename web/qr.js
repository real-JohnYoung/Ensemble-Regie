"use strict";

// Local QR encoder for short IPv4 join links. Version 3, level M, byte mode,
// one 44-byte data block and 26 error correction bytes. No network requests.
function joinMatrix(url) {
  const bytes = new TextEncoder().encode(url);
  if (bytes.length > 42) throw Error("Join link too long");
  const bits = [];
  function put(value, length) {
    for (let i = length - 1; i >= 0; i--) bits.push((value >> i) & 1);
  }
  put(4, 4);
  put(bytes.length, 8);
  for (const b of bytes) put(b, 8);
  put(0, 4);
  for (let i = 0; bits.length < 44 * 8; i++) put(i % 2 ? 0x11 : 0xec, 8);

  // Reed-Solomon parity over the QR field.
  function multiply(a, b) {
    let value = 0;
    while (b) {
      if (b & 1) value ^= a;
      a = (a << 1) ^ (a & 128 ? 0x11d : 0);
      b >>= 1;
    }
    return value;
  }
  const generator = [1];
  for (let power = 1; generator.length <= 26; power = multiply(power, 2)) {
    generator.push(0);
    for (let i = generator.length - 1; i > 0; i--)
      generator[i] ^= multiply(power, generator[i - 1]);
  }
  const parity = Array(26).fill(0);
  for (let i = 0; i < bits.length; i += 8) {
    const factor = parity.shift() ^ bits.slice(i, i + 8).reduce((n, b) => 2 * n + b, 0);
    parity.push(0);
    for (let j = 0; j < 26; j++) parity[j] ^= multiply(factor, generator[j + 1]);
  }
  for (const b of parity) put(b, 8);

  const size = 29;
  const grid = Array.from({ length: size }, () => Array(size).fill(null));
  for (let i = 0; i < size; i++) grid[i][6] = grid[6][i] = 1 - (i % 2);
  function square(cx, cy, radius) {
    for (let y = Math.max(0, cy - radius); y <= Math.min(size - 1, cy + radius); y++)
      for (let x = Math.max(0, cx - radius); x <= Math.min(size - 1, cx + radius); x++) {
        const d = Math.max(Math.abs(x - cx), Math.abs(y - cy));
        grid[y][x] = Number(radius === 4 ? d !== 2 && d !== 4 : d !== 1);
      }
  }
  square(3, 3, 4);
  square(25, 3, 4);
  square(3, 25, 4);
  square(22, 22, 2);
  // Both copies of the format information for level M and mask 0.
  for (let i = 0; i < 15; i++) {
    const bit = (0x5412 >> i) & 1;
    if (i < 8) grid[i < 6 ? i : i + 1][8] = bit;
    else grid[8][i === 8 ? 7 : 14 - i] = bit;
    if (i < 8) grid[8][size - 1 - i] = bit;
    else grid[size - 15 + i][8] = bit;
  }
  grid[size - 8][8] = 1;
  let pos = 0,
    up = true;
  for (let right = size - 1; right > 0; right -= 2) {
    if (right === 6) right--;
    for (let i = 0; i < size; i++) {
      const y = up ? size - 1 - i : i;
      for (let x = right; x >= right - 1; x--) {
        if (grid[y][x] !== null) continue;
        grid[y][x] = (bits[pos++] || 0) ^ Number((x + y) % 2 === 0);
      }
    }
    up = !up;
  }
  return grid;
}

function drawJoinCode(canvas, address, code) {
  const grid = joinMatrix(address + "/#p=" + code);
  const unit = 10;
  canvas.width = canvas.height = (grid.length + 8) * unit;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#101113";
  grid.forEach((row, y) =>
    row.forEach((dark, x) => {
      if (dark) ctx.fillRect((x + 4) * unit, (y + 4) * unit, unit, unit);
    }),
  );
}
