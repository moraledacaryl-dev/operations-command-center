import { notFound } from 'next/navigation';
import Workspace from './Workspace';

export default function Page() {
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true') notFound();
  return <Workspace />;
}
