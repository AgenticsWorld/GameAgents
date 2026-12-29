import * as Phaser from 'phaser';
import { boot } from './core/shell.js';

// The shell owns the rules and the clock; Phaser draws. Move rules into Phaser systems only when you need its physics.
boot((host, model) => new Promise((resolve) => {
  const sprites = new Map();
  class Stage extends Phaser.Scene {
    create() {
      this.player = this.add.rectangle(0, 0, model.player.size, model.player.size, 0xd87757);
      resolve({ draw: (m) => this.sync(m) });
    }
    sync(m) {
      this.player.setPosition(m.player.x, m.player.y);
      const alive = new Set();
      for (const z of m.hazards) {
        alive.add(z.id);
        if (!sprites.has(z.id)) sprites.set(z.id, this.add.rectangle(z.x, z.y, z.size, z.size, 0x8d8d94));
        sprites.get(z.id).setPosition(z.x, z.y);
      }
      for (const [id, s] of sprites) if (!alive.has(id)) { s.destroy(); sprites.delete(id); }
    }
  }
  new Phaser.Game({ type: Phaser.AUTO, parent: host, width: model.width, height: model.height, backgroundColor: '#1b1b1f', banner: false,
    audio: { noAudio: true }, input: { keyboard: false }, scale: { mode: Phaser.Scale.FIT, autoCenter: Phaser.Scale.NO_CENTER }, scene: Stage });
}));
