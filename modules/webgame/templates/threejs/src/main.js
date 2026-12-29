import * as THREE from 'three';
import { boot } from './core/shell.js';

boot((host, model) => {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  host.append(renderer.domElement);
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#1b1b1f');
  const camera = new THREE.PerspectiveCamera(45, 1, 1, 4000);
  scene.add(new THREE.HemisphereLight('#ffffff', '#3a3a40', 2.2));
  const sun = new THREE.DirectionalLight('#ffffff', 2); sun.position.set(200, 500, 300); scene.add(sun);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(model.width, model.height), new THREE.MeshStandardMaterial({ color: '#2a2a30' }));
  floor.rotation.x = -Math.PI / 2; scene.add(floor);
  const cube = new THREE.BoxGeometry(1, 1, 1), grey = new THREE.MeshStandardMaterial({ color: '#8d8d94' });
  const player = new THREE.Mesh(cube, new THREE.MeshStandardMaterial({ color: '#d87757' })); scene.add(player);
  const meshes = new Map();
  const place = (mesh, o) => { mesh.scale.setScalar(o.size); mesh.position.set(o.x - model.width / 2, o.size / 2, o.y - model.height / 2); };
  const fit = () => {
    camera.aspect = innerWidth / innerHeight;
    const back = Math.max(620, (model.width / camera.aspect) * 1.35);
    camera.position.set(0, back * 0.95, model.height / 2 + back * 0.55); camera.lookAt(0, 0, 20); camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1)); renderer.setSize(innerWidth, innerHeight);
  };
  addEventListener('resize', fit); fit();
  return {
    draw(m) {
      place(player, m.player);
      const alive = new Set();
      for (const z of m.hazards) {
        alive.add(z.id);
        if (!meshes.has(z.id)) { const mesh = new THREE.Mesh(cube, grey); meshes.set(z.id, mesh); scene.add(mesh); }
        place(meshes.get(z.id), z);
      }
      for (const [id, mesh] of meshes) if (!alive.has(id)) { scene.remove(mesh); meshes.delete(id); }
      renderer.render(scene, camera);
    },
  };
});
