import { inventoryTrainingRoles } from '@/lib/inventory-training-role-group';
import { approvedCompanions } from '@/lib/inventory-training-companions';
import { readFile } from 'node:fs/promises';

export const dynamic = 'force-dynamic';
export async function GET(request: Request, context: {params: Promise<{role: string; clip: string}>}) {
  const {role, clip} = await context.params;
  if(!(await inventoryTrainingRoles()).includes(role))return new Response('Not available.',{status:404});
  const entry = (await approvedCompanions())[clip];
  if (!entry || !entry.roles.includes(role)) return new Response('Reference video not available.', {status:404});
  const revision=new URL(request.url).searchParams.get('rev');
  if(revision && revision!==entry.sha256) return new Response('Video changed.',{status:409});
  const data = await readFile(entry.path);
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
