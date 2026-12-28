import './globals.css';
import './practice-training.css';
import './interactive-training.css';
import './resources.css';
import './mobile.css';
import './polish.css';
import './capabilities.css';
import './interactions.css';
import './accessibility.css';
import './ui-v3.css';
import './ui-v3-accessibility.css';
import './ui-v3-core.css';
import './ui-v3-operations.css';
import './ui-v3-decisions-content.css';
import './ui-v3-admin-system.css';
import './ui-v3-property-media.css';
import './ui-mockup-pass2.css';
import './ui-mockup-pass3.css';
import './ui-mockup-pass4.css';
import './ui-mockup-pass5.css';
import './ui-mockup-pass6.css';
import './ui-mockup-pass7.css';
import './ui-room-media.css';
import './ui-mockup-pass8.css';
import './ui-readability.css';
import './ui-marketing-calendar.css';
import './ui-hospitality-pass1.css';
import './ui-hospitality-pass1-accessibility.css';
import './ui-hospitality-pass1-workspaces.css';
import './ui-hospitality-pass1-workspaces-final.css';
import './ui-hospitality-pass2.css';
import './ui-hospitality-scale-pass.css';
import './ui-hospitality-scale-corrections.css';
import './ui-hospitality-project-card-final.css';
import './ui-clean-modern-pass.css';
import './ui-product-prototype.css';
import './workspace.css';
import type { Metadata, Viewport } from 'next';
import { ResortViewerBoundary } from '@/components/ResortViewerBoundary';
import { PropertyMediaSync } from '@/components/PropertyMediaSync';
import { RolePresentationSync } from '@/components/RolePresentationSync';

export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  title: {
    default: 'Hidden Oasis Operations',
    template: '%s · Hidden Oasis Operations',
  },
  description: 'Daily tasks, rooms, team updates and approvals at Hidden Oasis.',
  applicationName: 'Hidden Oasis Operations',
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: '#173126',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-PH">
      <body>
        <PropertyMediaSync />
        <RolePresentationSync />
        <ResortViewerBoundary>{children}</ResortViewerBoundary>
      </body>
    </html>
  );
}
