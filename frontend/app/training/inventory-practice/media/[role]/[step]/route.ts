import { inventoryTrainingRoles } from '@/lib/inventory-training-role-group';
import { approvedMedia } from '@/lib/inventory-training-media';
import { readFile } from 'node:fs/promises';

export const dynamic = 'force-dynamic';
export async function GET(request: Request, context: {params: Promise<{role: string; step: string}>}) {
  const {role, step} = await context.params;
  if(!(await inventoryTrainingRoles()).includes(role))return new Response('Not available.',{status:404});
  const entry = (await approvedMedia())[role + ':' + step];
  if (!entry) return new Response('Video not published.', {status:404});
  const data = await readFile(entry.file);
  const headers = {'Content-Type':'video/mp4','Accept-Ranges':'bytes','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'};
  const range = request.headers.get('range');
  if (!range) return new Response(data, {headers:{...headers,'Content-Length':String(data.length)}});
  const match = /^bytes=(\d*)-(\d*)$/.exec(range);
  const start = match?.[1] ? +match[1] : match?.[2] ? Math.max(0,data.length - +match[2]) : NaN;
  const end = match?.[1] && match?.[2] ? Math.min(+match[2],data.length-1) : data.length-1;
  if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 0 || start > end || start >= data.length)
    return new Response(null,{status:416,headers:{...headers,'Content-Range':'bytes */'+data.length}});
  const body = data.subarray(start, end+1);
  return new Response(body,{status:206,headers:{...headers,'Content-Length':String(body.length),'Content-Range':`bytes ${start}-${end}/${data.length}`}});
}
