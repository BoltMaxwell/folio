import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Folio · LaTeX manuscript studio',
  description: 'An isolated local LaTeX workspace with click-to-source manuscript navigation.',
  robots: { index: false, follow: false },
};
// A present-mode slides window (`?present=…`, components/present-slides.tsx) is black from its first paint: this runs in
// the head, before the body is parsed, and marks <html> so globals.css keeps it black until the slides mount.
const PRESENT_BLACK = "if(new URLSearchParams(location.search).has('present')){var h=document.documentElement;h.setAttribute('data-present','');h.style.background='#000';h.style.colorScheme='dark';}";
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" data-theme="light" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: PRESENT_BLACK }} /></head><body>{children}</body></html>;
}
