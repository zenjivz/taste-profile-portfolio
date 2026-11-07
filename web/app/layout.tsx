import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Taste Profile / Source Preview',
  description: 'An interactive graph built from fictional examples.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
