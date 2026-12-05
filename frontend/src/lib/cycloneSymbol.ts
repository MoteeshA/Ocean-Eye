// Meteorological tropical-cyclone glyph drawn on a canvas for MapLibre icons.
// Arms curl counter-clockwise in the Northern Hemisphere and clockwise in the
// Southern Hemisphere, matching the storm's real rotation.

export function cycloneSymbol(color: string, southern: boolean, size = 64): ImageData | null {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const c = size / 2;
  const r = size * 0.16;

  ctx.translate(c, c);
  if (southern) ctx.scale(-1, 1);

  const arm = () => {
    ctx.beginPath();
    ctx.moveTo(r * 0.15, -r * 0.95);
    ctx.bezierCurveTo(r * 1.2, -r * 1.9, r * 2.4, -r * 1.6, r * 2.75, -r * 0.55);
    ctx.bezierCurveTo(r * 2.05, -r * 1.05, r * 1.25, -r * 0.95, r * 0.95, -r * 0.15);
    ctx.closePath();
  };

  // Dark outline first so the glyph reads on bright cloud imagery.
  ctx.lineJoin = 'round';
  for (const pass of ['outline', 'fill'] as const) {
    for (const turn of [0, Math.PI]) {
      ctx.save();
      ctx.rotate(turn);
      arm();
      if (pass === 'outline') {
        ctx.lineWidth = size * 0.07;
        ctx.strokeStyle = 'rgba(8,10,12,0.9)';
        ctx.stroke();
      } else {
        ctx.fillStyle = color;
        ctx.fill();
      }
      ctx.restore();
    }
    ctx.beginPath();
    ctx.arc(0, 0, r * 1.18, 0, Math.PI * 2);
    if (pass === 'outline') {
      ctx.lineWidth = size * 0.07;
      ctx.strokeStyle = 'rgba(8,10,12,0.9)';
      ctx.stroke();
    } else {
      ctx.fillStyle = color;
      ctx.fill();
    }
  }
  // Eye.
  ctx.beginPath();
  ctx.arc(0, 0, r * 0.42, 0, Math.PI * 2);
  ctx.fillStyle = '#0b0d10';
  ctx.fill();

  return ctx.getImageData(0, 0, size, size);
}
