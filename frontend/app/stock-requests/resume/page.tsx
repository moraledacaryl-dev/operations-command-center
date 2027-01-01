'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import {Top} from '@/components/Top';
import {api,ApiError} from '@/lib/api';
import {getStoredUser} from '@/lib/session';
import '../stock-request.css';

type Receipt=Awaited<ReturnType<typeof api.stockRequestResumeNative>>;
const statuses:Record<string,string>={submitted:'Waiting for manager',approved:'Approved',rejected:'Not approved',converted:'Purchase order created',cancelled:'Cancelled'};
const validReference=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
export default function NativeOriginReceipt(){
 const originalActor=useRef<number|null>(null),sequence=useRef(0),blocked=useRef(false);
 const [receipt,setReceipt]=useState<Receipt|null>(null),[busy,setBusy]=useState(true),[message,setMessage]=useState(''),[isBlocked,setIsBlocked]=useState(false);
 const check=useCallback(async()=>{
  if(blocked.current)return;
  const version=++sequence.current,current=()=>version===sequence.current;
  const deny=()=>{blocked.current=true;setIsBlocked(true);setReceipt(null);setMessage('Your signed-in account changed. Return to Inventory and open the original request again.');};
  setBusy(true);setMessage('');setReceipt(null);
  try{
   const ref=new URLSearchParams(window.location.search).get('ref');
   if(!ref||!validReference.test(ref)){setMessage('Open the original request link from Inventory.');return;}
   const user=await api.me();if(!current())return;
   const actor=Number(user.id);
   if(!Number.isSafeInteger(actor)||actor<=0)throw Error('Your signed-in account could not be verified.');
   if(originalActor.current!==null&&originalActor.current!==actor){deny();return;}
   originalActor.current=actor;
   const result=await api.stockRequestResumeNative(actor,ref);
   if(!current())return;
   const verified=await api.me();if(!current())return;
   if(Number(verified.id)!==actor){deny();return;}
   if(result.id!==ref||result.reference!==`PR-SR-${ref}`||!Array.isArray(result.lines))throw Error('The original request could not be confirmed.');
   setReceipt(result);
  }catch(error){
   if(!current())return;
   if(error instanceof ApiError&&error.status===409){deny();return;}
   setMessage(error instanceof Error?error.message:'The original request could not be checked.');
  }finally{if(current())setBusy(false)}
 },[]);
 useEffect(()=>{
  void check();
  const onFocus=()=>{if(document.visibilityState==='visible')void check();};
  const onVisibility=()=>{if(document.visibilityState==='hidden'){sequence.current++;setReceipt(null);}else onFocus();};
  const onStorage=()=>{if(originalActor.current!==null&&getStoredUser()?.id!==originalActor.current){sequence.current++;blocked.current=true;setIsBlocked(true);setReceipt(null);setBusy(false);setMessage('Your signed-in account changed. Return to Inventory and open the original request again.');}};
  window.addEventListener('focus',onFocus);window.addEventListener('storage',onStorage);document.addEventListener('visibilitychange',onVisibility);
  return()=>{sequence.current++;window.removeEventListener('focus',onFocus);window.removeEventListener('storage',onStorage);document.removeEventListener('visibilitychange',onVisibility)};
 },[check]);
 return <div className="delivery-desk stock-request-desk"><Top title="Check original stock request"/>
  <section className="card" style={{maxWidth:650,padding:20}} aria-label="Original request">
   <p>Check the request you already sent in Inventory. This page never sends a new request.</p>
   {busy?<p role="status">Checking the original request…</p>:message?<div role="alert"><p>{message}</p><p>Do not enter another request. Return to Inventory to retry the original reference.</p></div>:receipt?<div>
    <h2>{statuses[receipt.status]??'Request status unavailable'}</h2><p>Reference: <strong>{receipt.reference}</strong></p><p>{receipt.location_name}</p>
    {receipt.lines.map(line=><p key={line.item_id}>{line.item_name} × {line.quantity} {line.unit}</p>)}
    {receipt.note&&<p>{receipt.note}</p>}<p>This is the original Inventory request. No new request or stock movement was created.</p>
   </div>:null}
   <div style={{display:'flex',gap:12,flexWrap:'wrap',marginTop:16}}>
    {!busy&&!isBlocked&&<button className="btn" onClick={()=>void check()}>Check again</button>}
    <a className="btn secondary" href="https://inventory.hiddenoasis.app/stock-requests">Return to Inventory</a>
   </div>
  </section>
 </div>;
}
