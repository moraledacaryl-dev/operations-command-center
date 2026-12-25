import { notFound } from 'next/navigation';
import InventoryPractice from './InventoryPractice';
import { approvedMedia } from '@/lib/inventory-training-media';
import { approvedCompanions } from '@/lib/inventory-training-companions';
import { inventoryTrainingRoles } from '@/lib/inventory-training-role-group';

export const dynamic = 'force-dynamic';
export default async function Page() {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') notFound();
  const allowedRoles=await inventoryTrainingRoles();
  if(!allowedRoles.length)notFound();
  const media = await approvedMedia();
  const videos = Object.fromEntries(Object.entries(media).filter(([key])=>allowedRoles.includes(key.split(':')[0])).map(([key, entry]) => [key, entry.revision]));
  const refs=await approvedCompanions();
  const companions=Object.fromEntries(Object.entries(refs).filter(([,entry])=>entry.roles.some(role=>allowedRoles.includes(role))).map(([key,x])=>[key,{title:x.title,roles:x.roles,revision:x.sha256,note:x.note}]));
  return <InventoryPractice videos={videos} companions={companions} allowedRoles={allowedRoles} />;
}
