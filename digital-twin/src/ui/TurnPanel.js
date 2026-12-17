import { arms } from '../controllers/ApproachFlows.js';
import { movement, scenarios } from '../controllers/TurnScenarios.js';

export function turnPanel(root, data, highlight) {
  const panel=root.querySelector('[data-turns]');
  panel.innerHTML=`
    <div class="turn-tabs"><button data-evidence>Evidence</button><button data-model>Scenario</button></div>
    <div data-audit></div>
    <div data-assume hidden>
      <p>Illustrative only · No U-turns. Each five-minute interval assigns all entries in proportion to the observed exit totals after balancing.</p>
      <label>Rave 3 → Chunni Ganj <output></output></label>
      <input type="range" aria-label="Rave 3 to Chunni Ganj scenario" min="0" max="100" value="50">
      <div class="turn-scale"><span>Minimum</span><span>Maximum</span></div>
    </div>
    <table aria-label="Turning movements"><thead><tr><th>From ↓ / To →</th><th>Rave 3</th><th>Chunni</th><th>Rajeev</th></tr></thead><tbody></tbody></table>
    <p data-detail></p>
    <details><summary>Method and limits</summary>
    Entries and exits come from independent cameras. Matching counts or timestamps cannot verify a trip.
    The scenario scales each exit column to the entry total and rounds by largest remainder.
    The slider moves each five-minute matrix through its feasible range. The midpoint is arbitrary.
    Ranges are mathematical limits under these assumptions, not confidence intervals.
    Vehicles crossing interval boundaries and unseen approaches are not modeled.
    Road geometry suggests directions. Movement permissions remain unverified.</details>
    <button data-download>Export turn matrix CSV</button>`;
  const q=s=>panel.querySelector(s);
  const slider=q('input');
  let model=false, selected=[0,1], context, records;
  function render(){
    if(!context)return;
    const {start,minutes,rows}=context;
    const entry=rows.filter(r=>r.movement==='entry'), exit=rows.filter(r=>r.movement==='exit');
    const sum=rs=>rs.reduce((s,r)=>s+r.count,0);
    const inputs=data.rows.filter(r=>Date.parse(r.start)>=start && Date.parse(r.start)<start+minutes*60000);
    const audited=inputs.every(r=>r.unresolved && Object.values(r.unresolved).reduce((s,n)=>s+n,0)===r.count);
    const cells=model?scenarios(data.rows,start,minutes,Number(slider.value)/100):null;
    q('[data-assume]').hidden=!model;
    q('[data-model]').setAttribute('aria-pressed',String(model));
    q('[data-evidence]').setAttribute('aria-pressed',String(!model));
    q('[data-audit]').textContent=!audited?'Pairing evidence unavailable':model?
      `Modeled trips · ${sum(entry)} entries. ${sum(exit)-sum(entry)} excess exits outside the model.`:
      `0 verified pairs from ${sum(entry)} proposed entries. All ${sum(exit)} exits remain unlinked.`;
    q('output').textContent=cells?cells[0].count+' trips':'—';
    const body=q('tbody');
    body.replaceChildren();
    records=[];
    arms.forEach((from,i)=>{
      const tr=body.insertRow();
      tr.insertCell().textContent=['Rave 3','Chunni Ganj','Rajeev Pump'][i];
      arms.forEach((to,j)=>{
        const td=tr.insertCell();
        if(i===j){td.textContent='—';td.title='U-turn excluded';return;}
        const cell=cells?.find(c=>c.i===i&&c.j===j);
        const dir=movement(i,j);
        const button=document.createElement('button');
        button.textContent=(cell?cell.count:'N/A')+' · '+dir;
        button.title=from+' → '+to;
        button.setAttribute('aria-pressed',String(i===selected[0]&&j===selected[1]));
        button.onclick=()=>{selected=[i,j];render();};
        td.append(button);
        records.push([new Date(start).toISOString(),minutes,model?'illustrative':'unverified',from,to,dir,
          entry[i].count,exit[j].count,cell?.count??'',cell?.low??'',cell?.high??'']);
      });
    });
    const [i,j]=selected;
    const cell=cells?.find(c=>c.i===i&&c.j===j);
    const detail=cell?`${cell.count} modeled trips · feasible ${cell.low}–${cell.high}`:
      model?'No feasible allocation':`${entry[i].count} entering · ${exit[j].count} exiting. No continuous track links these gates.`;
    q('[data-detail]').textContent=`${arms[i]} → ${arms[j]} · ${movement(i,j)}. ${detail}`;
    highlight(i,j,Boolean(cell));
  }
  q('[data-evidence]').onclick=()=>{model=false;render();};
  q('[data-model]').onclick=()=>{model=true;render();};
  slider.oninput=render;
  q('[data-download]').onclick=()=>{
    const csv=['start_utc,minutes,status,from,to,direction,arm_entries,arm_exits,scenario_count,min,max',
      ...records.map(row=>row.join(','))].join('\n');
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));
    link.download='allenganj-turns-'+(model?'scenario':'evidence')+'.csv';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  return value=>{context=value;render();};
}
