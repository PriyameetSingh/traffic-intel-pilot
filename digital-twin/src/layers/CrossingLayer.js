import * as THREE from 'three';
import { makeProjector } from '../workers/geo-utils.js';

// Ground overlays in the existing scene sit close to y=0. This small explicit
// height keeps the proposal drawing readable without implying surveyed elevation.
const SAVED_Y = 0.65;
const DRAFT_Y = 0.85;

function disposeChildren(group) {
  for (const child of [...group.children]) {
    group.remove(child);
    child.geometry?.dispose();
    if (Array.isArray(child.material)) child.material.forEach((material) => material.dispose());
    else child.material?.dispose();
  }
}

/** WGS84 crossing geometry rendered independently of any detector run. */
export class CrossingLayer {
  constructor(scene, cityConfig) {
    this.scene = scene;
    this.project = makeProjector(cityConfig.origin);
    this.group = new THREE.Group();
    this.group.name = 'iitk-crossing-operator-drawn-unsurveyed';
    this.saved = new THREE.Group();
    this.draft = new THREE.Group();
    this.group.add(this.saved, this.draft);
    this.scene.add(this.group);
  }

  _points(coordinates, y) {
    return coordinates.map(([lon, lat]) => {
      const point = this.project(lon, lat);
      return new THREE.Vector3(point.x, y, point.z);
    });
  }

  _zone(group, coordinates, { color, opacity, y }) {
    if (!coordinates?.length) return;
    const points = this._points(coordinates, y);
    if (points.length >= 3) {
      const positions = new Float32Array(points.length * 3);
      points.forEach((point, index) => {
        positions[index * 3] = point.x;
        positions[index * 3 + 1] = y;
        positions[index * 3 + 2] = point.z;
      });
      const triangles = THREE.ShapeUtils.triangulateShape(
        points.map((point) => new THREE.Vector2(point.x, point.z)), [],
      );
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      geometry.setIndex(triangles.flat());
      geometry.computeVertexNormals();
      const fill = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
        color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false,
      }));
      fill.renderOrder = 20;
      group.add(fill);
    }

    const outline = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.95, depthWrite: false }),
    );
    outline.renderOrder = 21;
    group.add(outline);

    const vertices = new THREE.Points(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.PointsMaterial({ color, size: 7, sizeAttenuation: false, depthTest: false }),
    );
    vertices.renderOrder = 23;
    group.add(vertices);
  }

  _midpoint(group, midpoint, { y, draft = false }) {
    if (!midpoint) return;
    const points = this._points([midpoint.start, midpoint.end], y);
    const geometry = new THREE.BufferGeometry().setFromPoints(points);
    const line = new THREE.Line(geometry, new THREE.LineDashedMaterial({
      color: draft ? 0xffd166 : 0xff9f43,
      dashSize: 2,
      gapSize: 1,
      transparent: true,
      opacity: 1,
      depthWrite: false,
    }));
    line.computeLineDistances();
    line.renderOrder = 22;
    group.add(line);

    const markers = new THREE.Points(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.PointsMaterial({ color: 0xffd166, size: 9, sizeAttenuation: false, depthTest: false }),
    );
    markers.renderOrder = 24;
    group.add(markers);
  }

  setGeometry(geometry) {
    disposeChildren(this.saved);
    if (!geometry) return;
    this._zone(this.saved, geometry.zone.coordinates, { color: 0x22d3ee, opacity: 0.14, y: SAVED_Y });
    this._midpoint(this.saved, geometry.midpoint, { y: SAVED_Y + 0.03 });
  }

  /** points includes the pointer's live rubber-band position when supplied by the editor. */
  setDraft(draft) {
    disposeChildren(this.draft);
    if (!draft) return;
    if (draft.mode === 'zone') {
      this._zone(this.draft, draft.points, { color: 0x67e8f9, opacity: 0.24, y: DRAFT_Y });
    } else if (draft.mode === 'midpoint' && draft.points.length >= 2) {
      this._midpoint(this.draft, { start: draft.points[0], end: draft.points[1] }, { y: DRAFT_Y, draft: true });
    } else if (draft.mode === 'midpoint') {
      const points = this._points(draft.points, DRAFT_Y);
      if (points.length) {
        const marker = new THREE.Points(
          new THREE.BufferGeometry().setFromPoints(points),
          new THREE.PointsMaterial({ color: 0xffd166, size: 9, sizeAttenuation: false, depthTest: false }),
        );
        marker.renderOrder = 24;
        this.draft.add(marker);
      }
    }
  }

  dispose() {
    disposeChildren(this.saved);
    disposeChildren(this.draft);
    this.scene.remove(this.group);
  }
}
