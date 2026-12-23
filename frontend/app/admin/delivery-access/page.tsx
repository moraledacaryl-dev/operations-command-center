'use client';
import {useState,useEffect} from 'react';
import {api} from '@/lib/api';
import {Top} from '@/components/Top';
import '@/app/expected-deliveries/delivery.css';
export default function DeliveryAccess(){
 const [rows,setRows]=useState<Awaited<ReturnType<typeof api.deliverySettings>>>([]),[err,setErr]=useState(''),[busy,setBusy]=useState<number|null>(null);
 const load=()=>api.deliverySettings().then(setRows).catch(e=>setErr(e.message));useEffect(()=>{void load()},[]);
 async function change(id:number,enabled:boolean){setBusy(id);setErr('');try{await api.setDeliveryGrant(id,enabled);await load()}catch(e){setErr((e as Error).message)}finally{setBusy(null)}}
 return <div className="delivery-desk"><Top title="Receive deliveries"/><p>Allow existing Front Desk staff to confirm only deliveries assigned to them. No new login required.</p>{err&&<p role="alert">{err}</p>}<div className="card" style={{display:'grid',gap:12,padding:18}}>{rows.map(r=><div key={r.operations_user_id} style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:12,flexWrap:'wrap'}}><div><strong>{r.display_name}</strong><p>{r.enabled?(r.ready?'Receiving enabled':'Not ready — check account status'):'Receiving turned off'}</p></div><button className="btn" disabled={busy!==null||(!r.eligible&&!r.enabled)} onClick={()=>change(r.operations_user_id,!r.enabled)}>{r.enabled?'Turn off':'Enable receiving'}</button></div>)}</div></div>;
}
