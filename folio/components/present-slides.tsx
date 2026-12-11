'use client';
// The audience window of present mode (notes/008-present-mode.md): the current page image on black and nothing else.
// It is opened by the notes view with `?project=…&present=<build id>&page=…` and gets its build and page over a
// BroadcastChannel (lib/present.ts), so it never fetches the deck's status and stays pinned to the presented build.
import { currentProject } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { pageUrl } from '@/components/deck-slide';
import { type DeckBuild } from '@/lib/deck';
import { channelName, presentAction, presentPage, type PresentMessage } from '@/lib/present';

const WIDTH = 2400;
const IDLE_MS = 3000;
const RETRIES = 3;
// Set once the full-screen hint has been dismissed; per window, so it survives a reload of the slides window.
const HINT_KEY = 'folio-present-hint-dismissed';
function hintDismissed(): boolean {
  try { return sessionStorage.getItem(HINT_KEY) === '1'; } catch { return false; }
}

export function PresentSlides() {
  const [build, setBuild] = useState<DeckBuild | null>(null);
  const [page, setPage] = useState(1);
  // The image on screen. It changes only once the next page's image has decoded, so a move never flashes.
  const [shown, setShown] = useState<{ src: string; page: number } | null>(null);
  const [hint, setHint] = useState(() => !hintDismissed());
  const [idle, setIdle] = useState(false);
  const channel = useRef<BroadcastChannel | null>(null);

  const receive = useEffectEvent((message: PresentMessage) => {
    if (message.type === 'state') { setBuild(message.build); setPage(message.page); }
    else if (message.type === 'page') setPage(message.page);
    else if (message.type === 'end') window.close();
  });
  useEffect(() => {
    const present = new URLSearchParams(window.location.search).get('present') || '';
    const opened = new BroadcastChannel(channelName(currentProject(), present));
    channel.current = opened;
    opened.onmessage = event => receive(event.data as PresentMessage);
    opened.postMessage({ type: 'hello' } satisfies PresentMessage);
    const leave = () => opened.postMessage({ type: 'bye' } satisfies PresentMessage);
    window.addEventListener('pagehide', leave);
    document.title = 'Slides';
    return () => { window.removeEventListener('pagehide', leave); opened.close(); channel.current = null; };
  }, []);

  // Decode the wanted page off screen, then swap it in. A page that will not load after a few tries shows black rather
  // than leaving the previous slide up as if it were the current one.
  useEffect(() => {
    if (!build) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const attempt = (retry: number) => {
      const src = pageUrl(build, page, WIDTH, retry);
      const image = new Image();
      image.src = src;
      image.decode().then(() => { if (!cancelled) setShown({ src, page }); }, () => {
        if (cancelled) return;
        if (retry < RETRIES) timer = setTimeout(() => attempt(retry + 1), 1000);
        else setShown({ src: '', page });
      });
    };
    attempt(0);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [build, page]);

  // Any key or click dismisses the hint for good.
  function dismissHint() {
    setHint(false);
    try { sessionStorage.setItem(HINT_KEY, '1'); } catch { /* The hint is hidden for this page load. */ }
  }
  function move(next: number) {
    if (next === page) return;
    setPage(next);
    channel.current?.postMessage({ type: 'page', page: next } satisfies PresentMessage);
  }
  const keydown = useEffectEvent((event: KeyboardEvent) => {
    dismissHint();
    const action = presentAction(event);
    if (!action) return;
    event.preventDefault();
    if (action === 'fullscreen') {
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
      else void document.documentElement.requestFullscreen().catch(() => {});
    } else if (build) move(presentPage(page, action, build.pages.length));
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => keydown(event);
    let timer = setTimeout(() => setIdle(true), IDLE_MS);
    const pointer = () => { setIdle(false); clearTimeout(timer); timer = setTimeout(() => setIdle(true), IDLE_MS); };
    window.addEventListener('keydown', key); window.addEventListener('mousemove', pointer);
    return () => { window.removeEventListener('keydown', key); window.removeEventListener('mousemove', pointer); clearTimeout(timer); };
  }, []);

  const size = build && shown ? build.pages[shown.page - 1] || build.pages[0] : null;
  return <div className={`present-slides ${idle ? 'present-idle' : ''}`} onClick={dismissHint}>
    {build && shown && size && <div className="present-slide" data-page={shown.page}
      style={{ aspectRatio: `${size.width} / ${size.height}`, width: `min(100cqw, 100cqh * ${size.width / size.height})` }}
      onClick={() => move(presentPage(page, 'next', build.pages.length))}>
      {shown.src && <img src={shown.src} alt={`Slide page ${shown.page}`} decoding="sync" draggable={false} />}
    </div>}
    {build && page < build.pages.length && <img className="present-preload" src={pageUrl(build, page + 1, WIDTH)} alt="" aria-hidden="true" />}
    {build && hint && <p className="present-hint">Press F for full screen</p>}
  </div>;
}
