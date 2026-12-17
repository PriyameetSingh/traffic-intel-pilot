import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export function vehicleGeometry(id, style) {
  const {size:[w,h,l],color} = style;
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
    // Window pillars and front/rear split lights stay legible at street zoom.
    const pillars = id === 'bus' ? 6 : 1;
    for (let i=1; i<=pillars; i++)
      box(w*.91,h*.36,.08,0,h*.77,l*(offset+cabin*(i/(pillars+1)-.5)),color);
    if (id === 'auto') box(w*.95,.12,l*.9,0,h,-.04*l,0xffbf32);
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
