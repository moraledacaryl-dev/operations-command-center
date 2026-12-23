import { notFound } from 'next/navigation';
import InventoryPractice from './InventoryPractice';
import { approvedMedia } from '@/lib/inventory-training-media';

export const dynamic = 'force-dynamic';
export default async function Page() {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') notFound();
  const media = await approvedMedia();
  const videos = Object.fromEntries(Object.entries(media).map(([key, entry]) => [key, entry.revision]));
  return <InventoryPractice videos={videos} />;
}
