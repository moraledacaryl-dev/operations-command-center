'use client';
import {FormEvent,useEffect,useState} from 'react';
import {Top} from '@/components/Top';
import {api,ApiError} from '@/lib/api';
import {getStoredUser} from '@/lib/session';
import './stock-request.css';
type Catalog=Awaited<ReturnType<typeof api.stockRequestCatalog>>;
type History=Awaited<ReturnType<typeof api.stockRequestHistory>>;
type Pending={key:string;body:{location_id:string;item_id:string;quantity:string;note:string;grant_revision:number}};
const statusLabel=(s:string)=>({submitted:'Waiting for owner',approved:'Approved',rejected:'Not approved'}[s]||s);
export default function StockRequests(){
 const [catalog,setCatalog]=useState<Catalog|null>(null),[history,setHistory]=useState<History>([]),[store,setStore]=useState(''),[item,setItem]=useState(''),[quantity,setQuantity]=useState(''),[note,setNote]=useState(''),[message,setMessage]=useState(''),[pending,setPending]=useState<Pending|null>(null),[busy,setBusy]=useState(false),[actorId,setActorId]=useState<number|null>(null);
 const storageKey=actorId?'ho-ops-stock-request:'+actorId:'';
 useEffect(()=>{
   const onChange=()=>{if(actorId && getStoredUser()?.id!==actorId)window.location.reload()};
   window.addEventListener('storage',onChange);
   window.addEventListener('pageshow',onChange);
   return ()=>{window.removeEventListener('storage',onChange);window.removeEventListener('pageshow',onChange)};
 },[actorId]);
 useEffect(()=>{const user=getStoredUser();if(user?.id){const key='ho-ops-stock-request:'+user.id;setActorId(user.id);try{const previous=JSON.parse(sessionStorage.getItem(key)||'null') as Pending|null;if(previous?.key&&previous.body){setPending(previous);setStore(previous.body.location_id);setItem(previous.body.item_id);setQuantity(previous.body.quantity);setNote(previous.body.note);setMessage('Retry your previous request. Do not submit it twice.')}}catch{sessionStorage.removeItem(key)}}},[]);
 useEffect(()=>{if(!actorId)return;let active=true;setBusy(true);api.stockRequestCatalog(actorId,store||undefined).then(x=>{if(!active)return;setCatalog(x);if(!store&&x.location_id)setStore(x.location_id)}).catch(e=>{if(active)setMessage(e.message)}).finally(()=>{if(active)setBusy(false)});return()=>{active=false}},[actorId,store]);
 async function refresh(){if(!actorId)return;try{setHistory(await api.stockRequestHistory(actorId))}catch(e){setMessage((e as Error).message)}}
 useEffect(()=>{void refresh()},[actorId]);
 const selected=catalog?.items.find(x=>x.id===item);const grant=catalog?.locations.find(x=>x.id===store);
 async function send(e:FormEvent){e.preventDefault();if(!grant||!selected||!actorId||!storageKey||busy)return;const body={location_id:store,item_id:item,quantity,note:note.trim(),grant_revision:grant.grant_revision};if(pending&&JSON.stringify(pending.body)!==JSON.stringify(body)){setMessage('Store assignment or request changed. Ask your manager to check.');return}const current=pending||{key:crypto.randomUUID(),body};setPending(current);sessionStorage.setItem(storageKey,JSON.stringify(current));setBusy(true);setMessage('');try{await api.submitStockRequest(actorId,{...current.body,client_reference:current.key});setPending(null);sessionStorage.removeItem(storageKey);setItem('');setQuantity('');setNote('');setMessage('Request sent. Your manager will check it. Stock has not changed.');await refresh()}catch(e){if(e instanceof ApiError&&[400,403,422].includes(e.status)){setPending(null);sessionStorage.removeItem(storageKey)}setMessage((e as Error).message)}finally{setBusy(false)}}
 const field={width:'100%',minHeight:46,font:'inherit'};
 return <div className="delivery-desk stock-request-desk"><Top title="Request stock"/><section className="card" style={{maxWidth:620,padding:18}}>{catalog?.locations.length===0?<p>Ask your manager to assign your supply store.</p>:<form onSubmit={send} style={{display:'grid',gap:14}}><label>Store<select aria-label="Store" style={field} required value={store} disabled={busy||!!pending} onChange={e=>{setStore(e.target.value);setItem('')}}><option value="">Choose store</option>{catalog?.locations.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label><label>Item<select aria-label="Item" style={field} required value={item} disabled={busy||!!pending} onChange={e=>setItem(e.target.value)}><option value="">Choose item</option>{catalog?.items.map(x=><option key={x.id} value={x.id}>{x.name} · {x.unit}</option>)}</select></label><label>Quantity {selected?'('+selected.unit+')':''}<input aria-label="Quantity" style={field} type="number" required min={selected?10**-selected.precision:1} step={selected?10**-selected.precision:1} value={quantity} disabled={busy||!!pending} onChange={e=>setQuantity(e.target.value)}/></label><label>Note (optional)<textarea aria-label="Note" style={field} maxLength={300} value={note} disabled={busy||!!pending} onChange={e=>setNote(e.target.value)}/></label><button className="btn" style={{minHeight:46}} disabled={busy||!storageKey||!grant||!selected||!quantity}>{pending?'Retry request':'Send request'}</button></form>}{message&&<p role="status">{message}</p>}</section><section className="card" style={{marginTop:14,padding:16}}><h2>My requests</h2>{!history.length?<p>No requests yet.</p>:history.map(row=><article key={row.id} style={{padding:'10px 0',borderBottom:'1px solid var(--line)'}}><strong>{row.lines.map(l=>`${l.item_name} × ${Number(l.quantity)} ${l.unit}`).join(', ')}</strong><p>{row.location_name} · {statusLabel(row.status)}</p></article>)}</section></div>
}
