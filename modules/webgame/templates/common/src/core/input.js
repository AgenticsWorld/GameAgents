// Keyboard, touch and gamepad mapped to named actions. Bindings live in data/control.json.
export function createInput(target, bindings) {
  const keys = new Set(), pointers = new Map();
  let keyboardAxis = 0;
  const codes = (name) => bindings.keyboard[name] || [];
  const known = new Set(Object.values(bindings.keyboard).flat());
  const refresh = () => {
    keyboardAxis = (codes('right').some((c) => keys.has(c)) ? 1 : 0) - (codes('left').some((c) => keys.has(c)) ? 1 : 0);
  };
  addEventListener('keydown', (e) => {
    if (!known.has(e.code) || e.target.closest?.('button,input,textarea,select')) return;
    keys.add(e.code); refresh(); e.preventDefault();
  });
  addEventListener('keyup', (e) => { keys.delete(e.code); refresh(); });
  addEventListener('blur', () => { keys.clear(); pointers.clear(); refresh(); });
  target.addEventListener('pointerdown', (e) => pointers.set(e.pointerId, e.clientX));
  target.addEventListener('pointermove', (e) => { if (pointers.has(e.pointerId)) pointers.set(e.pointerId, e.clientX); });
  for (const type of ['pointerup', 'pointercancel']) addEventListener(type, (e) => pointers.delete(e.pointerId));
  const gamepadAxis = () => {
    for (const pad of navigator.getGamepads?.() || []) if (pad && Math.abs(pad.axes[0]) > 0.25) return pad.axes[0];
    return 0;
  };
  return {
    /** Horizontal movement, -1 to 1. Holding the left or right half of the screen works on touch devices. */
    axis() {
      if (pointers.size) return [...pointers.values()].at(-1) < innerWidth / 2 ? -1 : 1;
      return keyboardAxis || gamepadAxis();
    },
  };
}
