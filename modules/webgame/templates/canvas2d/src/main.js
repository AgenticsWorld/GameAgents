import { boot } from './core/shell.js';

boot((host, model) => {
  const canvas = document.createElement('canvas'), g = canvas.getContext('2d');
  host.append(canvas);
  const fit = () => {
    const scale = Math.min(innerWidth / model.width, innerHeight / model.height), dpr = Math.min(2, devicePixelRatio || 1);
    canvas.style.width = `${model.width * scale}px`; canvas.style.height = `${model.height * scale}px`;
    canvas.width = Math.round(model.width * scale * dpr); canvas.height = Math.round(model.height * scale * dpr);
    g.setTransform(canvas.width / model.width, 0, 0, canvas.height / model.height, 0, 0);
  };
  addEventListener('resize', fit); fit();
  const box = (o, color) => { g.fillStyle = color; g.fillRect(o.x - o.size / 2, o.y - o.size / 2, o.size, o.size); };
  return {
    draw(m) {
      g.fillStyle = '#1b1b1f'; g.fillRect(0, 0, m.width, m.height);
      for (const z of m.hazards) box(z, '#8d8d94');
      box(m.player, '#d87757');
    },
  };
});
