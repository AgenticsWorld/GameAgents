// Greybox rules shared by all three templates: move sideways, avoid falling blocks, survive.
// Pure logic with no drawing, so tests and balance simulations can import it directly.
import { createRng } from './rng.js';

export function createModel(tuning, seed = 1) {
  const m = { width: tuning.world.width, height: tuning.world.height };
  let rng, spawnIn;
  m.reset = (nextSeed = seed) => {
    seed = nextSeed; rng = createRng(seed); spawnIn = tuning.hazard.first_s;
    Object.assign(m, { seed, time: 0, score: 0, over: false, hazards: [], nextId: 1,
      player: { x: m.width / 2, y: m.height - tuning.player.size * 1.5, vx: 0, size: tuning.player.size } });
  };
  m.update = (dt, axis) => {
    if (m.over) return;
    const { player } = m, p = tuning.player;
    m.time += dt; m.score = Math.floor(m.time * tuning.score_per_s);
    const target = axis * p.speed, change = p.accel * dt;
    player.vx += Math.max(-change, Math.min(change, target - player.vx));
    player.x = Math.max(player.size / 2, Math.min(m.width - player.size / 2, player.x + player.vx * dt));
    const h = tuning.hazard, level = Math.min(1, m.time / h.ramp_s);
    spawnIn -= dt;
    if (spawnIn <= 0) {
      spawnIn = h.interval_start_s + (h.interval_end_s - h.interval_start_s) * level;
      const size = rng.range(h.size_min, h.size_max);
      m.hazards.push({ id: m.nextId++, x: rng.range(size / 2, m.width - size / 2), y: -size, size,
        vy: h.speed_start + (h.speed_end - h.speed_start) * level });
    }
    for (const z of m.hazards) {
      z.y += z.vy * dt;
      if (Math.abs(z.x - player.x) < (z.size + player.size) / 2 && Math.abs(z.y - player.y) < (z.size + player.size) / 2) m.over = true;
    }
    m.hazards = m.hazards.filter((z) => z.y < m.height + z.size);
  };
  m.reset(seed);
  return m;
}
