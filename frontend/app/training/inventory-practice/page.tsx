import { notFound } from 'next/navigation';
import InventoryPractice from './InventoryPractice';

export default function Page() {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') notFound();
  return <InventoryPractice />;
}
