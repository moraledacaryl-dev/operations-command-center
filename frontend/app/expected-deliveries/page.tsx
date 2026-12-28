'use client';
import {useState,useEffect,useRef} from 'react';
import {api,ApiError} from '@/lib/api';
import {Top} from '@/components/Top';
import './delivery.css';
type Line={id:string;item_name:string;unit:string;expected_quantity:string;remaining_quantity:string};
type Delivery={receiver_context:string;id:string;revision:number;destination:string;status:string;lines:Line[];cod_amount_due?:string;cod_payment_reported?:boolean};
function qty(value:string,unit:string){const display=value.includes('.')?value.replace(/0+$/,'').replace(/\.$/,''):value;return `${display} ${unit.toUpperCase()==='PC'?'pcs':unit.toLowerCase()}`;}
type Count={accepted:string;rejected:string;rejection_reason:string};
// Keep only a digest and a random key across reloads. Never cache receipt evidence.
async function submitDelivery(d:Delivery, action:'receipt'|'cod', payload:object){
 const actor=d.receiver_context;
 if(!actor)throw Error('Reopen Expected deliveries to confirm your permission.');
 const slot=['ho-delivery',actor,d.id,d.revision,action].join(':');
 const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(payload)));
 const digest=Array.from(new Uint8Array(hash)).join('.');
 const previous=JSON.parse(sessionStorage.getItem(slot)??'null');
 if(previous && (previous.digest!==digest || !previous.key)){
   throw Error('Retry with the original values or ask your manager to check this delivery.');
 }
 const key=previous?.key??crypto.randomUUID();
 sessionStorage.setItem(slot,JSON.stringify({digest,key}));
 const send=action==='receipt'?api.confirmExpectedDelivery:api.reportDeliveryCOD;
 try{
   await send(d.id,actor,{...payload,idempotency_key:key});
 }catch(error){
   // Validation failures are definitive. An uncertain result must keep its key.
   if(error instanceof ApiError && error.status===422)sessionStorage.removeItem(slot);
   throw error;
 }
 sessionStorage.removeItem(slot);
}

export default function ExpectedDeliveries(){
 const sending=useRef(false);
 async function submit(d:Delivery,action:'receipt'|'cod',payload:object){
   if(sending.current)return;
   sending.current=true;
   setBusy(true);
   setError('');
   try{
     await submitDelivery(d,action,payload);
     setSelected(null);
     setCod(null);
     setNotice(action==='receipt'?'Confirmed. Accepted items have been recorded.':'Actual payment reported for owner and Accounting review.');
     setRows([]);
     await load();
   }catch(e){
     setError((e as Error).message);
     if(e instanceof ApiError && [401,403,404,409].includes(e.status)){
       setRows([]);setSelected(null);setCod(null);setProof('');setPayRef('');setDifference('');setActual('');
     }
   }finally{sending.current=false;setBusy(false)}
 }
 const [cod,setCod]=useState<Delivery|null>(null),[actual,setActual]=useState(''),[proof,setProof]=useState(''),[payRef,setPayRef]=useState(''),[difference,setDifference]=useState('');
 const [rows,setRows]=useState<Delivery[]>([]),[selected,setSelected]=useState<Delivery|null>(null),[counts,setCounts]=useState<Record<string,Count>>({}),[ref,setRef]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 async function load(){try{setRows(await api.expectedDeliveries())}catch(e){setError((e as Error).message)}}useEffect(()=>{void load()},[]);
 function choose(d:Delivery){setSelected(d);setCounts(Object.fromEntries(d.lines.filter(l=>Number(l.remaining_quantity)>0).map(l=>[l.id,{accepted:'',rejected:'0',rejection_reason:''}])));setRef('');setError('');setNotice('')}
 async function confirm(){if(!selected||busy)return;setError('');const lines=Object.entries(counts).filter(([,v])=>Number(v.accepted||0)+Number(v.rejected||0)>0).map(([line_id,v])=>({line_id,accepted:v.accepted||'0',rejected:v.rejected||'0',rejection_reason:v.rejection_reason}));if(!ref.trim()||!lines.length){setError('Enter parcel reference and quantities actually received.');return}const payload={revision:selected.revision,parcel_reference:ref.trim(),lines};await submit(selected,'receipt',payload)}
 async function sendCOD(){if(!cod||busy)return;const payload={revision:cod.revision,actual_amount:actual,evidence:proof,payment_reference:payRef.trim()||null,discrepancy:difference};await submit(cod,'cod',payload)}
 return <div className="delivery-desk"><Top title="Expected deliveries"/><p>Check the parcel, then record what actually arrived.</p>{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}{cod?<section className="card" style={{padding:18,maxWidth:660}}><h2>COD payment report</h2><p>Authorized amount due: ₱{cod.cod_amount_due}</p><p>Record a payment only after it has actually been made. Do not exceed the authorized amount.</p><label>Actual amount paid<input type="number" min="0.01" step="0.01" max={cod.cod_amount_due} value={actual} onChange={e=>setActual(e.target.value)}/></label><label>Actual payment transaction reference (if available)<input value={payRef} onChange={e=>setPayRef(e.target.value)}/></label><label>Receipt / payment evidence<input value={proof} onChange={e=>setProof(e.target.value)}/></label>{Number(actual)!==Number(cod.cod_amount_due)&&<label>Explain discrepancy<input value={difference} onChange={e=>setDifference(e.target.value)}/></label>}<button className="btn primary" disabled={busy||!actual||!proof} onClick={sendCOD}>Record actual payment</button><button className="btn delivery-secondary" disabled={busy} onClick={()=>setCod(null)}>Back</button></section>:!selected?<div style={{display:'grid',gap:14,gridTemplateColumns:'repeat(auto-fit,minmax(min(100%,280px),1fr))'}}>{rows.map(d=><article key={d.id} className="card" style={{padding:18}}><strong>{d.destination}</strong><p>Delivery {d.id.slice(-6).toUpperCase()}</p><p>{d.lines.filter(l=>Number(l.remaining_quantity)>0).length} items remaining</p><ul>{d.lines.filter(l=>Number(l.remaining_quantity)>0).map(l=><li key={l.id}>{l.item_name} · {qty(l.remaining_quantity,l.unit)}</li>)}</ul>{d.status!=='complete'&&<button className="btn primary" onClick={()=>choose(d)}>Check delivery</button>}{d.cod_amount_due&&!d.cod_payment_reported&&<div><p>COD authorized: ₱{d.cod_amount_due}</p><button className="btn delivery-secondary" onClick={()=>{setCod(d);setActual('');setProof('');setPayRef('');setDifference('')}}>Record COD payment</button></div>}</article>)}{!rows.length&&<p>No assigned deliveries.</p>}</div>:<section className="card" style={{padding:18,maxWidth:720}}><h2>{selected.destination}</h2><label>Parcel / delivery reference<input required value={ref} onChange={e=>setRef(e.target.value)} disabled={busy}/></label>{selected.lines.filter(l=>counts[l.id]).map(l=><fieldset key={l.id} style={{border:'1px solid #7775',padding:12,margin:'12px 0',borderRadius:12}}><legend>{l.item_name} · Expected: {qty(l.remaining_quantity,l.unit)}</legend><div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(130px,1fr))',gap:12}}>{(['accepted','rejected'] as const).map(k=><label key={k}>{k==='accepted'?'Accepted':'Rejected'}<input type="number" min="0" step="0.0001" inputMode="decimal" value={counts[l.id][k]} disabled={busy} onChange={e=>setCounts(c=>({...c,[l.id]:{...c[l.id],[k]:e.target.value}}))}/></label>)}</div>{Number(counts[l.id].rejected)>0&&<label>Reason for rejection<input required value={counts[l.id].rejection_reason} disabled={busy} onChange={e=>setCounts(c=>({...c,[l.id]:{...c[l.id],rejection_reason:e.target.value}}))}/></label>}</fieldset>)}<div style={{display:'flex',gap:12,flexWrap:'wrap'}}><button className="btn primary" disabled={busy} onClick={confirm}>{busy?'Confirming…':'Confirm received'}</button><button className="btn delivery-secondary" disabled={busy} onClick={()=>setSelected(null)}>Back</button></div></section>}</div>;
}
