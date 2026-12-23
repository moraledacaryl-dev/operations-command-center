import { approvedMedia } from '@/lib/inventory-training-media';
import { trainingQuestions } from '@/lib/inventory-training-questions';

export const dynamic = 'force-dynamic';
export async function POST(request: Request) {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') return new Response(null,{status:404});
  if (request.headers.get("origin") !== new URL(request.url).origin) return new Response(null,{status:403});
  let body;
  try { const raw = await request.text(); if(raw.length>4096) return new Response(null,{status:413}); body=JSON.parse(raw); } catch { return new Response(null,{status:400}); }
  const entry = (await approvedMedia())[String(body?.lesson)];
  if (!entry || entry.revision !== body?.revision) return Response.json({error:'Video not published or changed.'},{status:409});
  const rows = trainingQuestions(String(body.lesson),entry.revision);
  if(body.action==='questions' && body.acknowledged===true) return Response.json({questions:rows.map(row=>row.public)});
  if(body.action==='check' && body.acknowledged===true) {
    const passed=rows.length===2 && rows.every(row=>body.answers?.[row.public.id]===row.correct);
    return Response.json({passed,feedback:passed?'Questions passed. Start the separate sample exercise.':'Review the video and try the questions again.'});
  }
  return Response.json({error:'Acknowledge the video before requesting questions.'},{status:400});
}
