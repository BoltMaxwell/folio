'use client';
import { projectUrl } from '@/lib/paper-project';

import { useState } from 'react';
import { FileText, RotateCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { type DeckBuild } from '@/lib/deck';

// Same URL pattern as latex-pdf's PdfPage; `width` asks the server for a smaller rendering (thumbnails use 320).
export function pageUrl(build: DeckBuild, page: number, width?: number, retry = 0) {
  const query = [width ? `w=${width}` : '', retry ? `retry=${retry}` : ''].filter(Boolean).join('&');
  return projectUrl(`${build.pageBaseUrl || `/latex-api/build/${build.id}/page`}/${page}.png${query ? `?${query}` : ''}`);
}

/** The current slide, fitted inside its pane at the build's aspect ratio. Clicks report fractions of the slide. */
export function DeckSlide({ build, page, onSelect }: { build: DeckBuild; page: number; onSelect: (page: number, x: number, y: number) => void }) {
  const [shown, setShown] = useState('');
  const [failed, setFailed] = useState('');
  const [retry, setRetry] = useState(0);
  const size = build.pages[page - 1] || build.pages[0];
  if (!size) return null;
  const src = pageUrl(build, page, undefined, retry);
  return <div className="deck-stage">
    <div className="deck-paper" data-page={page} style={{ aspectRatio: `${size.width} / ${size.height}`, width: `min(100cqw, 100cqh * ${size.width / size.height})` }}>
      <img src={src} alt={`Slide page ${page}. Click to edit its LaTeX source.`} decoding="async" className={shown ? 'loaded' : ''}
        onLoad={() => { setShown(src); setFailed(''); }} onError={() => setFailed(src)}
        onClick={event => {
          const bounds = event.currentTarget.getBoundingClientRect();
          onSelect(page, (event.clientX - bounds.left) / bounds.width, (event.clientY - bounds.top) / bounds.height);
        }} />
      {(!shown || failed === src) && <div className="pdf-placeholder"><FileText /><span>{failed === src ? 'Slide could not load' : `Preparing page ${page}`}</span>{failed === src && <Button variant="outline" onClick={() => { setFailed(''); setRetry(retry + 1); }}><RotateCw />Retry</Button>}</div>}
    </div>
  </div>;
}

/** One thumbnail per frame (its last, fully revealed page), or one per page when the frame mapping is unavailable. */
export function DeckStrip({ build, current, onPick }: { build: DeckBuild; current: number; onPick: (frame: number) => void }) {
  const mapped = !!build.mapped && !!build.frames?.length;
  const overflow = new Set(build.overflow || []);
  const items = mapped ? build.frames.map((frame, index) => ({ index, page: frame.last, steps: frame.last - frame.first + 1, title: frame.title, over: overflow.has(index) }))
    : build.pages.map((_, index) => ({ index, page: index + 1, steps: 1, title: '', over: overflow.has(index) }));
  return <div className="deck-strip" aria-label={mapped ? 'Slides' : 'Pages'}>
    {items.map(item => <button key={`${build.id}-${item.index}`} aria-pressed={item.index === current} className="deck-thumb"
      title={`${mapped ? 'Slide' : 'Page'} ${item.index + 1}${item.title ? `: ${item.title}` : ''}${item.over ? ' (content runs off the slide)' : ''}${item.steps > 1 ? ` (${item.steps} steps)` : ''}`}
      onClick={() => onPick(item.index)}>
      <img src={pageUrl(build, item.page, 320)} alt="" loading="lazy" decoding="async"
        style={{ aspectRatio: build.pages[item.page - 1] ? `${build.pages[item.page - 1].width} / ${build.pages[item.page - 1].height}` : undefined }} />
      <span className="deck-thumb-number">{item.index + 1}</span>
      {item.over && <span className="deck-badge deck-overflow" aria-label="Overflow">!</span>}
      {item.steps > 1 && <span className="deck-badge deck-steps" aria-label={`${item.steps} steps`}>{item.steps}</span>}
    </button>)}
  </div>;
}
