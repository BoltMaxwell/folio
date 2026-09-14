import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Folio · LaTeX manuscript studio',
  description: 'An isolated local LaTeX workspace with click-to-source manuscript navigation.',
  robots: { index: false, follow: false },
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" data-theme="light" suppressHydrationWarning><body>{children}</body></html>;
}
