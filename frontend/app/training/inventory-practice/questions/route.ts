import { inventoryTrainingRoles } from '@/lib/inventory-training-role-group';
import { approvedMedia } from '@/lib/inventory-training-media';
import { trainingQuestions } from '@/lib/inventory-training-questions';

export const dynamic = 'force-dynamic';
// The standalone Next server normalizes its internal URL to localhost even
// when the learner opens 127.0.0.1. Accept that one loopback alias only if
// the browser Origin matches the actual Host header and same port. Hosted
// requests still require the exact existing origin. Never trust forwarded
// host/proto headers or permit arbitrary cross-origin requests.
function sameTrainingOrigin(request: Request) {
  const raw=request.headers.get('origin');
  if(!raw)return false;
  try {
    const origin=new URL(raw), internal=new URL(request.url);
    if(raw===internal.origin)return true;
    const host=request.headers.get('host');
    const loopback=(name:string)=>name==='localhost'||name==='127.0.0.1'||name==='[::1]';
    return origin.origin===raw&&origin.protocol==='http:'&&internal.protocol==='http:'&&
      loopback(origin.hostname)&&loopback(internal.hostname)&&host===origin.host&&origin.port===internal.port;
  } catch { return false; }
}

export async function POST(request: Request) {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') return Response.json({error:'Training unavailable.'},{status:404});
  if (!sameTrainingOrigin(request)) return Response.json({error:'Open the local training application to answer questions.'},{status:403});
  let body;
  try { const raw = await request.text(); if(raw.length>4096) return Response.json({error:'Answer too long.'},{status:413}); body=JSON.parse(raw); } catch { return Response.json({error:'Invalid answer.'},{status:400}); }
  if(!(await inventoryTrainingRoles()).includes(String(body?.lesson).split(':')[0])) return Response.json({error:'Use your assigned role.'},{status:409});
  const entry = (await approvedMedia())[String(body?.lesson)];
  if (!entry || entry.revision !== body?.revision) return Response.json({error:'Video not published or changed.'},{status:409});
  const rows = trainingQuestions(String(body.lesson),entry.revision);
  if(body.action==='questions' && body.acknowledged===true) return Response.json({questions:rows.map(row=>row.public)});
  if(body.action==='check' && body.acknowledged===true) {
    const passed=rows.length>=2 && rows.every(row=>body.answers?.[row.public.id]===row.correct);
    return Response.json({passed,feedback:passed?'Questions passed. Start the separate sample exercise.':'Review the video and try the questions again.'});
  }
  return Response.json({error:'Acknowledge the video before requesting questions.'},{status:400});
}
