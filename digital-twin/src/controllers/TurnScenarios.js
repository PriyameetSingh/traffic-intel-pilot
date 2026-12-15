import { arms, summarize } from './ApproachFlows.js';

// Outward east/north road vectors from the Allenganj replay geometry.
export const vectors = [[73.99-3.02,71.10+5.99],[44.61-3.02,-53.14+5.99],[-26.64-3.02,21.62+5.99]];

export function movement(i,j) {
  if(i===j) return 'U-turn';
  const [x,y]=vectors[i], [u,v]=vectors[j];
  const angle=Math.atan2(y*u-x*v,-x*u-y*v)*180/Math.PI;
  if(Math.abs(angle)<45) return 'Through';
  return angle>0?'Left':'Right';
}

// Allocate the entry total in proportion to exits. Largest remainders give
// integer margins. No camera identity or physical continuity is inferred.
export function solve(entries, exits, fraction) {
  const sum=a=>a.reduce((s,n)=>s+n,0);
  if(entries.length!==3 || exits.length!==3 ||
      [...entries,...exits].some(n=>!Number.isSafeInteger(n)||n<0) ||
      !Number.isFinite(fraction)||fraction<0||fraction>1) throw Error('Invalid turn inputs');
  const total=sum(entries), out=sum(exits);
  if(!total || out<total) return null;
  const scaled=exits.map(n=>n*total/out);
  const margins=scaled.map(Math.floor);
  const order=[0,1,2].sort((i,j)=>(scaled[j]-margins[j])-(scaled[i]-margins[i]));
  for(const i of order.slice(0,total-sum(margins))) margins[i]++;
  // With three arms, fixed margins and no U-turns, only A → B is free.
  const [A,B,C]=entries, [a,b]=margins;
  const low=Math.max(0,b-C,a+b-C-B);
  const high=Math.min(A,b,a+b-C);
  if(high<low) return null;
  function matrix(t) {
    return [[null,t,A-t],[a+b-C-t,null,B-a-b+C+t],[C-b+t,b-t,null]];
  }
  const first=matrix(low), last=matrix(high);
  const selected=matrix(low+Math.round((high-low)*fraction));
  return selected.flatMap((row,i)=>row.map((count,j)=>count===null?null:{
    i,j,count,low:Math.min(first[i][j],last[i][j]),high:Math.max(first[i][j],last[i][j]),
  }).filter(Boolean));
}

export function scenarios(rows,start,minutes,fraction) {
  let result;
  for(let offset=0;offset<minutes;offset+=5){
    const bins=summarize(rows,start+offset*60000,5);
    const counts=m=>arms.map(arm=>bins.find(r=>r.arm===arm && r.movement===m).count);
    const cells=solve(counts('entry'),counts('exit'),fraction);
    if(!cells) return null;
    if(!result) result=cells;
    else cells.forEach((cell,k)=>{
      for(const key of ['low','high','count']) result[k][key]+=cell[key];
    });
  }
  return result;
}
