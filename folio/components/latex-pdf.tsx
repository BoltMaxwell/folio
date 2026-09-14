'use client';
import { projectUrl } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useRef, useState, type RefObject } from 'react';
import { FileText, RotateCw } from 'lucide-react';
import { Button } from '@/components/ui/button';

export type Build = { id: string; revision: string; builtAt: string; seconds: number; pages: { width: number; height: number }[]; pageBaseUrl?: string };
export type Target = { page: number; x: number; y: number; token: number };

function PdfPage({ build, page, onSelect, target, title }: { build: Build; page: number;
  onSelect?: (page: number, x: number, y: number) => void; target: Target | null; title: string }) {
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const size = build.pages[page - 1];
  return <article className="pdf-sheet" data-page={page}>
    <div className="pdf-label"><span>Page {page}</span><span>{page} / {build.pages.length}</span></div>
    <div className="pdf-paper" data-readonly={!onSelect || undefined} style={{ aspectRatio: `${size.width} / ${size.height}` }}>
      <img src={projectUrl(`${build.pageBaseUrl || `/latex-api/build/${build.id}/page`}/${page}.png${retry ? `?retry=${retry}` : ''}`)}
        alt={`${title}, page ${page}.${onSelect ? ' Click text to edit its LaTeX source.' : ' Read-only reference.'}`}
        loading="lazy" decoding="async" className={loaded ? 'loaded' : ''}
        onLoad={() => { setLoaded(true); setError(false); }} onError={() => setError(true)}
        onClick={onSelect ? event => {
          const bounds = event.currentTarget.getBoundingClientRect();
          onSelect(page, (event.clientX - bounds.left) / bounds.width, (event.clientY - bounds.top) / bounds.height);
        } : undefined} />
      {!loaded && <div className="pdf-placeholder"><FileText /><span>{error ? 'Page could not load' : `Preparing page ${page}`}</span>{error && <Button variant="outline" onClick={() => { setError(false); setRetry(retry + 1); }}><RotateCw />Retry</Button>}</div>}
      {target?.page === page && <div key={target.token} className="source-marker" style={{ top: `${Math.max(0, Math.min(98, target.y / size.height * 100))}%` }} />}
    </div>
  </article>;
}

export function LatexPdf({ build, zoom, scrollRef, onPage, onSelect, target = null, title = 'Compiled manuscript', active = true }: {
  build: Build; zoom: number; scrollRef: RefObject<HTMLDivElement | null>;
  onPage: (page: number) => void; onSelect?: (page: number, x: number, y: number) => void; target?: Target | null; title?: string; active?: boolean;
}) {
  const report = useEffectEvent(onPage);
  const handledTarget = useRef<number | null>(null);
  const targetPageHeight = target ? build.pages[target.page - 1]?.height : undefined;
  useEffect(() => {
    const root = scrollRef.current;
    if (!root) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      if (!root.clientHeight) return;
      const line = root.getBoundingClientRect().top + 100;
      const pages = [...root.querySelectorAll<HTMLElement>('[data-page]')];
      const current = pages.find(page => page.getBoundingClientRect().bottom > line) || pages.at(-1);
      report(Number(current?.dataset.page || 1));
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(update); };
    root.addEventListener('scroll', schedule, { passive: true });
    const resize = new ResizeObserver(schedule); resize.observe(root); schedule();
    return () => { root.removeEventListener('scroll', schedule); resize.disconnect(); cancelAnimationFrame(frame); };
  }, [build.id, scrollRef]);
  useEffect(() => {
    if (!active || !target || !targetPageHeight || !scrollRef.current || handledTarget.current === target.token) return;
    const root = scrollRef.current;
    const sheet = root.querySelector<HTMLElement>(`[data-page="${target.page}"] .pdf-paper`);
    if (sheet && sheet.clientHeight) {
      root.scrollTo({ top: root.scrollTop + sheet.getBoundingClientRect().top - root.getBoundingClientRect().top + target.y / targetPageHeight * sheet.clientHeight - root.clientHeight * .35 });
      handledTarget.current = target.token;
    }
  }, [target, build.id, scrollRef, active, targetPageHeight]);
  return <div className="pdf-stack" style={{ width: `${zoom}%` }}>{build.pages.map((_, index) => <PdfPage key={`${build.id}-${index}`} build={build} page={index + 1} onSelect={onSelect} target={target} title={title} />)}</div>;
}
