import { notFound } from 'next/navigation';
import InventoryPractice from './InventoryPractice';
import { approvedMedia } from '@/lib/inventory-training-media';
import { approvedCompanions } from '@/lib/inventory-training-companions';

export const dynamic = 'force-dynamic';
export default async function Page() {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') notFound();
  const media = await approvedMedia();
  const videos = Object.fromEntries(Object.entries(media).map(([key, entry]) => [key, entry.revision]));
  const refs=await approvedCompanions();
  const companions=Object.fromEntries(Object.entries(refs).map(([key,x])=>[key,{title:x.title,roles:x.roles,revision:x.sha256,note:x.note}]));
  return <InventoryPractice videos={videos} companions={companions} />;
}
