import { vehicleGeometry } from './vehicleGeometry.js';
import * as THREE from 'three';
import { makeProjector } from '../workers/geo-utils.js';
import { DEFAULT_MAX_INTERPOLATION_GAP_MS, sampleTrack } from '../controllers/TrafficReplayMath.js';

export const CLASS_STYLES = Object.freeze({
  person: { color: 0xf6c945, size: [0.65, 1.7, 0.55] },
  pedestrian: { color: 0xf6c945, size: [0.65, 1.7, 0.55] },
  bicycle: { color: 0x63d7ff, size: [0.65, 1.25, 1.8] },
  motorcycle: { color: 0xf08cff, size: [0.75, 1.45, 2.1] },
  motorbike: { color: 0xf08cff, size: [0.75, 1.45, 2.1] },
  auto: { color: 0x78e08f, size: [1.35, 1.8, 2.6] },
  'auto-rickshaw': { color: 0x78e08f, size: [1.35, 1.8, 2.6] },
  car: { color: 0x4da3ff, size: [1.8, 1.5, 4.4] },
  bus: { color: 0xff9f43, size: [2.6, 3.2, 10] },
  truck: { color: 0xff6b6b, size: [2.55, 3, 7] },
  unknown: { color: 0xb7c2cc, size: [1.8, 1.7, 3.5] },
});

/** Resolve display style only; source class indices and exported names remain untouched. */
export function canonicalTrafficClass(name) {
  const normalized = String(name ?? '').trim().toLowerCase().replace(/[\s_]+/g, '-').replace(/-+/g, '-');
  if (['two-wheeler', 'motorcycle', 'motorbike'].includes(normalized)) return 'motorcycle';
  if (['three-wheeler', 'auto', 'auto-rickshaw'].includes(normalized)) return 'auto';
  if (['hatchback', 'sedan', 'suv', 'muv', 'van', 'car'].includes(normalized)) return 'car';
  if (['lcv', 'truck'].includes(normalized)) return 'truck';
  if (['bus', 'mini-bus', 'tempo-traveller'].includes(normalized)) return 'bus';
  if (normalized === 'bicycle') return 'bicycle';
  if (['person', 'pedestrian'].includes(normalized)) return 'person';
  return 'unknown';
}

export class TrafficReplayLayer {
  constructor(scene, cityConfig, { maxGapMs = DEFAULT_MAX_INTERPOLATION_GAP_MS } = {}) {
    this.scene = scene;
    this.project = makeProjector(cityConfig.origin);
    this.maxGapMs = maxGapMs;
    this.group = new THREE.Group();
    this.group.name = 'traffic-replay-proposal-analytics';
    this.scene.add(this.group);
    this.run = null;
    this.tracks = [];
    this.meshes = [];
    this.matrix = new THREE.Matrix4();
    this.scale = new THREE.Vector3();
    this.sample = {};
    this.counts = null;
    this.visibleTracks = 0;
  }

  load(run) {
    this.clear();
    this.run = run;
    const pole = this.project(run.pole.lng, run.pole.lat);
    this.tracks = run.tracks.map((track) => ({
      tid: track.tid,
      sourceSamples: track.samples,
      samples: track.samples.map((s) => [s[0], pole.x - s[1], pole.z + s[2], 0, 0, s[5], s[6]]),
    }));
    const classes = run.classes?.length ? run.classes : ['unknown'];
    for (let classIndex = 0; classIndex < classes.length; classIndex++) {
      const name = classes[classIndex];
      const id = canonicalTrafficClass(name);
      const style = CLASS_STYLES[id];
      const detailed = !['person','pedestrian','unknown'].includes(id);
      const [w,h,l] = style.size;
      const mesh = new THREE.InstancedMesh(
        detailed ? vehicleGeometry(id, style).translate(0,-h/2,0).scale(1/w,1/h,1/l)
          : new THREE.BoxGeometry(1, 1, 1),
        new THREE.MeshLambertMaterial(detailed ? {vertexColors:true} : {color:style.color}),
        Math.max(1, this.tracks.length),
      );
      mesh.name = `replay-class-${name}`;
      mesh.count = 0;
      mesh.frustumCulled = false;
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.userData.style = style;
      this.meshes.push(mesh);
      this.group.add(mesh);
    }
    this.counts = new Uint32Array(this.meshes.length);
    this.update(0);
  }

  update(timeMs) {
    const counts = this.counts;
    counts.fill(0);
    let visible = 0;
    for (const track of this.tracks) {
      const s = sampleTrack(track.samples, timeMs, this.maxGapMs, this.sample);
      if (!s) continue;
      let meshIndex = s.classIndex;
      if (meshIndex < 0 || meshIndex >= this.meshes.length) continue;
      const mesh = this.meshes[meshIndex];
      const index = counts[meshIndex]++;
      const previous = track.samples[s.sampleIndex];
      const next = track.samples[Math.min(s.sampleIndex + 1, track.samples.length - 1)];
      const dx = next[1] - previous[1], dz = next[2] - previous[2];
      const heading = Math.abs(dx) + Math.abs(dz) > 1e-8 ? Math.atan2(dx, dz) : 0;
      const size = mesh.userData.style.size;
      this.matrix.makeRotationY(heading);
      this.scale.set(size[0], size[1], size[2]);
      this.matrix.scale(this.scale);
      this.matrix.setPosition(s.east, size[1] / 2 + 0.04, s.north);
      mesh.setMatrixAt(index, this.matrix);
      visible++;
    }
    for (let i = 0; i < this.meshes.length; i++) {
      const mesh = this.meshes[i];
      if (mesh.count !== counts[i] || counts[i] > 0) mesh.instanceMatrix.needsUpdate = true;
      mesh.count = counts[i];
    }
    this.visibleTracks = visible;
    return visible;
  }

  clear() {
    for (const mesh of this.meshes) {
      this.group.remove(mesh);
      mesh.geometry.dispose();
      mesh.material.dispose();
      mesh.dispose();
    }
    this.meshes = [];
    this.tracks = [];
    this.run = null;
    this.visibleTracks = 0;
  }

  dispose() {
    this.clear();
    this.scene.remove(this.group);
  }
}
