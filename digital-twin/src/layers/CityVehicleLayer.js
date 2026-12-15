import * as THREE from 'three';
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { CLASS_STYLES } from './TrafficReplayLayer.js';

// One distance clock for the whole map. Each lane loops within its polygon.
// No inference about which roads connect, signal phases or actual trips.
function lane(points, roadClass, sites, seed) {
  const distances = [0];
  for (let i = 1; i < points.length; ++i) {
    const [x,z] = points[i], [a,b] = points[i-1];
    distances.push(distances[i-1] + Math.hypot(x-a, z-b));
  }
  const [x,z] = points[Math.floor(points.length/2)];
  let nearest = Infinity, site = 0;
  sites.forEach((p,i) => {
    const d = (p.x-x)**2 + (p.z-z)**2;
    if (d < nearest) { nearest = d; site = i; }
  });
  const length = distances.at(-1);
  return {points, distances, length, site, seed, roadClass,
    bounds: new THREE.Sphere(new THREE.Vector3(x,1,z), length+8),
    speed: (roadClass === 0 ? 14 : roadClass === 1 ? 10 : 7) * (.85 + .3*seed)};
}

export function poseAt(path, distance, pose) {
  const {points, distances} = path;
  let lo = 0, hi = points.length - 1;
  while (hi-lo > 1) {
    const mid = (lo+hi) >> 1;
    if (distances[mid] <= distance) lo = mid;
    else hi = mid;
  }
  const [x,z] = points[lo], [u,v] = points[hi];
  const t = (distance-distances[lo]) / (distances[hi]-distances[lo]);
  pose.x = x+(u-x)*t;
  pose.z = z+(v-z)*t;
  pose.angle = Math.atan2(u-x,v-z);
  return pose;
}

function model(id) {
  const {size:[w,h,l],color} = CLASS_STYLES[id];
  const parts = [];
  function box(width,height,length,x,y,z,paint) {
    const g = new THREE.BoxGeometry(width,height,length).translate(x,y,z);
    const colors = new Float32Array(g.attributes.position.count*3);
    const tint = new THREE.Color(paint);
    for (let i=0;i<colors.length;i+=3) tint.toArray(colors,i);
    g.setAttribute('color', new THREE.BufferAttribute(colors,3));
    parts.push(g);
  }
  const dark = 0x162d42;
  const bike = id === 'motorcycle' || id === 'bicycle';
  if (bike) {
    box(w*.7,h*.36,l*.78,0,h*.4,0,color);
    box(w*.85,h*.42,l*.22,0,h*.73,0,dark);
    box(.34,.32,.36,0,h,.07,0xf8ede1);
  } else {
    box(w,h*.47,l,0,h*.355,0,color);
    const cabin = id === 'truck' ? .28 : id === 'car' ? .57 : .91;
    const offset = id === 'truck' ? .35 : -.04;
    box(w*.89,h*.37,l*cabin,0,h*.77,l*offset,dark);
    box(w*.87,h*.085,l*cabin*.73,0,h*.955,l*offset,color);
    if (id === 'truck') box(w,h*.48,l*.67,0,h*.74,-l*.165,0xdee6ef);
    for (const side of [-1,1]) {
      box(w*.19,.17,.06,side*w*.32,h*.37,l*.5,0xfff9be);
      box(w*.22,.18,.06,side*w*.32,h*.37,-l*.5,0xe32818);
    }
  }
  const r = Math.min(.48, l*.135,.32*h);
  for (const side of bike ? [0] : [-1,1]) {
    for (const end of [-1,1]) {
      const wheel = new THREE.CylinderGeometry(r,r,.22,10).rotateZ(Math.PI/2)
        .translate(side*(w/2-.08),r,end*l*.325);
      wheel.setAttribute('color', new THREE.BufferAttribute(new Float32Array(wheel.attributes.position.count*3).fill(.024),3));
      parts.push(wheel);
    }
  }
  return mergeGeometries(parts);
}

function batch(geometry, material, capacity, name) {
  const mesh = new THREE.InstancedMesh(geometry, material, capacity);
  mesh.name = name;
  mesh.frustumCulled = false;
  mesh.count = 0;
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  return mesh;
}

const loadColors = {
  flowing: new THREE.Color(0x15965c), busy: new THREE.Color(0xf49a14), high: new THREE.Color(0xe33044),
};
const trafficInk = new THREE.Color(0x102739);

// Reuse the vehicle paths so road shading and moving traffic agree at every zoom.
function roadOverlay(paths) {
  const positions = [];
  for (const path of paths) {
    path.segmentStart = positions.length / 6;
    for (let i=1; i<path.points.length; ++i) {
      const [x,z] = path.points[i-1], [u,v] = path.points[i];
      positions.push(x,.08,z,u,.08,v);
    }
  }
  const geometry = new LineSegmentsGeometry();
  geometry.setPositions(positions);
  geometry.setColors(new Float32Array(positions.length));
  const roads = new LineSegments2(geometry, new LineMaterial({
    vertexColors:true, linewidth:2.4, transparent:true, opacity:.82, depthWrite:false, toneMapped:false,
    polygonOffset:true, polygonOffsetFactor:-1, polygonOffsetUnits:-2,
  }));
  roads.name = 'modeled-road-load';
  roads.renderOrder = 100;
  return roads;
}

export class CityVehicleLayer {
  constructor(scene, routes, sites, mix) {
    this.group = new THREE.Group();
    this.group.name = 'kanpur-city-traffic';
    this.paths = routes.map(([kind, points],i) => lane(points,kind,sites,((i+1)*.61803398875)%1));
    this.matrix = new THREE.Matrix4();
    this.scale = new THREE.Vector3();
    this.frustum = new THREE.Frustum();
    this.vehicleBounds = new THREE.Sphere(new THREE.Vector3(),6);
    this.pose = {};
    this.seconds = 0;
    this.mix = mix;
    const limit = this.paths.reduce((sum,p) => sum + Math.ceil(p.length/20),0);
    this.traces = batch(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial({
      depthWrite:false, depthTest:false, transparent:true, toneMapped:false,
    }),limit,'moving-flow');
    this.traces.renderOrder = 101;
    this.group.add(this.traces);
    this.models = mix.map(({id}) => {
      const mesh = batch(model(id),new THREE.MeshLambertMaterial({vertexColors:true}),limit,id);
      this.group.add(mesh);
      return mesh;
    });
    this.roads = roadOverlay(this.paths);
    this.roads.visible = false;
    scene.add(this.group, this.roads);
  }

  hasRoadNear({x,z}, radius = 200) {
    const target = new THREE.Vector3(x,0,z);
    const segment = new THREE.Line3();
    const closest = new THREE.Vector3();
    return this.paths.some(({bounds,points}) => {
      if (bounds.distanceToPoint(target) > radius) return false;
      for (let i=1; i<points.length; i++) {
        segment.start.set(points[i-1][0],0,points[i-1][1]);
        segment.end.set(points[i][0],0,points[i][1]);
        segment.closestPointToPoint(target,true,closest);
        if (closest.distanceToSquared(target) <= radius*radius) return true;
      }
      return false;
    });
  }

  setDemand(snapshot) {
    const colors = this.roads.geometry.attributes.instanceColorStart.data;
    for (const path of this.paths) {
      const site = snapshot.junctions[path.site];
      const spacing = Math.max(20, (path.roadClass === 2 ? 40 : 26)/site.load_ratio);
      path.count = Math.floor(path.length/spacing + path.seed);
      path.color = loadColors[site.band];
      for (let i=0; i<path.points.length-1; i++) {
        const offset = (path.segmentStart+i)*6;
        path.color.toArray(colors.array, offset);
        path.color.toArray(colors.array, offset+3);
      }
    }
    colors.needsUpdate = true;
  }

  update(dt, camera, distance, height) {
    const metresPerPixel = 2*distance*Math.tan(camera.fov*Math.PI/360)/height;
    // Accelerate the illustration at city scale so traffic crosses several
    // pixels per second. Integrating instead of rescaling time avoids jumps.
    this.speedFactor = Math.max(1, Math.min(24, metresPerPixel*.85));
    this.seconds += Math.min(dt,.25)*this.speedFactor;
    camera.updateMatrixWorld();
    this.frustum.setFromProjectionMatrix(this.matrix.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse));
    const {matrix, pose, traces} = this;
    for (const mesh of this.group.children) mesh.count = 0;
    const close = metresPerPixel < 1.3;
    const stride = Math.max(1,metresPerPixel*13);
    for (const p of this.paths) {
      if (!p.count || !this.frustum.intersectsSphere(p.bounds)) continue;
      const spacing = p.length / p.count;
      // Keep space between marks even on paired lanes. Prefer arterial roads
      // from afar, then progressively reveal the shorter local streets.
      const step = close ? 1 : Math.max(1,Math.ceil(stride/spacing));
      if (!close && p.roadClass === 2 && p.length < metresPerPixel*(5+16*p.seed)) continue;
      for (let i=0; i<p.count; i+=step) {
        const d = ((i+p.seed)*spacing + this.seconds*p.speed) % p.length;
        poseAt(p,d,pose);
        if (close) {
          this.vehicleBounds.center.set(pose.x,1,pose.z);
          if (!this.frustum.intersectsSphere(this.vehicleBounds)) continue;
        }
        matrix.makeRotationY(pose.angle);
        if (close) {
          let value = (p.seed + i*.41421356) % 1;
          let k = 0;
          while (k < this.mix.length-1 && (value-=this.mix[k].share)>0) k++;
          const mesh = this.models[k];
          matrix.setPosition(pose.x,.045,pose.z);
          mesh.setMatrixAt(mesh.count++,matrix);
        } else {
          matrix.scale(this.scale.set(2.3*metresPerPixel,.6,Math.min(p.length*.6,5*metresPerPixel)));
          matrix.setPosition(pose.x,1,pose.z);
          traces.setColorAt(traces.count,this.roads.visible ? trafficInk : p.color);
          traces.setMatrixAt(traces.count++,matrix);
        }
      }
    }
    for (const mesh of this.group.children) {
      if (mesh.count) {
        for (const attribute of [mesh.instanceMatrix,mesh.instanceColor]) {
          if (!attribute) continue;
          attribute.clearUpdateRanges();
          attribute.addUpdateRange(0, mesh.count*attribute.itemSize);
          attribute.needsUpdate = true;
        }
      }
    }
  }
}
