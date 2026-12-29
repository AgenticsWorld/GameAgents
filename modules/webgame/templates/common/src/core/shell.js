// Menu, HUD, pause and restart. The renderer only needs { draw(model, dt) }.
import { installContract } from './contract.js';
import { createAudio } from './audio.js';
import { createInput } from './input.js';
import { createLoop } from './loop.js';
import { createModel } from './model.js';
import { load, save } from './storage.js';

const $ = (id) => document.getElementById(id);
const json = async (path) => {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
};

export async function boot(createRenderer) {
  const [meta, tuning, control, text] = await Promise.all(
    ['./game.json', './data/tuning.json', './data/control.json', './data/text.json'].map(json));
  const audio = createAudio(), model = createModel(tuning, meta.seed || 1);
  const input = createInput($('game'), control.bindings);
  const game = {
    scene: 'menu', paused: false,
    snapshot: () => ({ scene: game.scene, paused: game.paused, seed: model.seed, time: +model.time.toFixed(3), score: model.score,
      best: load('best', 0), player: { x: Math.round(model.player.x) }, hazards: model.hazards.length }),
    start() { audio.unlock(); game.reset(); },
    reset(seed) { model.reset(seed); show('play'); },
    pause() { if (game.scene === 'play' && !game.paused) { game.paused = true; menu(text.paused, text.resume); } },
    resume() { if (game.paused) { game.paused = false; hideMenu(); } },
  };
  const { markReady } = installContract(game, meta);
  const menu = (hint, action) => { $('hint').textContent = hint; $('btn-start').textContent = action; $('menu').hidden = false; $('btn-start').focus(); };
  const hideMenu = () => { $('menu').hidden = true; };
  const show = (scene) => {
    game.scene = scene; game.paused = false; $('hud').hidden = scene === 'menu';
    if (scene === 'play') hideMenu();
    else menu(scene === 'over' ? `${text.over} ${model.score} · ${text.best} ${load('best', 0)}` : text.hint, scene === 'over' ? text.again : text.start);
  };
  const muteLabel = () => { $('btn-mute').textContent = audio.muted ? text.sound_off : text.sound_on; $('btn-mute').setAttribute('aria-pressed', String(audio.muted)); };
  $('btn-start').addEventListener('click', () => (game.paused ? game.resume() : game.start()));
  $('btn-pause').addEventListener('click', () => game.pause());
  $('btn-mute').addEventListener('click', () => { audio.unlock(); audio.setMuted(!audio.muted); muteLabel(); });
  addEventListener('keydown', (e) => { if (e.code === 'Escape' || e.code === 'KeyP') (game.paused ? game.resume() : game.pause()); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) game.pause(); });

  const renderer = await createRenderer($('game'), model, tuning);
  createLoop({
    update(dt) {
      if (game.scene !== 'play' || game.paused) return;
      model.update(dt, input.axis());
      if (model.over) { audio.beep(120, 0.3); if (model.score > load('best', 0)) save('best', model.score); show('over'); }
    },
    render() { $('score').textContent = model.score; renderer.draw(model); },
  }).start();
  muteLabel(); show('menu'); markReady();
}
