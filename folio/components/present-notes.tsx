'use client';
// The presenter's side of present mode (notes/008-present-mode.md): a full-viewport notes view over the deck screen,
// pinned to the build presenting started with, driving the slides window (present-slides.tsx) over a BroadcastChannel.
import { api, currentProject } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { type DeckBuild, frameOfPage } from '@/lib/deck';
import { matchNotes, parseNotes, plainTitle, renderNotes, type NoteMatch, parseTimeLimit } from '@/lib/notes';
import { channelName, presentAction, presentPage, slidesUrl, type PresentMessage, formatPace, paceLate, paceSeconds } from '@/lib/present';

const SIZE_KEY = 'folio-present-notes-size';
const SIZES = { min: 16, max: 72, step: 4, initial: 32 };

/** Open (or reuse) this project's slides window. Call it from a click handler, or the popup blocker refuses it. */
export function openSlides(build: DeckBuild, page: number): Window | null {
  const project = currentProject();
  return window.open(slidesUrl(project, build.id, page), `folio-slides-${project}`, 'popup');
}

function readSize(): number {
  try {
    const stored = Number(localStorage.getItem(SIZE_KEY));
    return stored >= SIZES.min && stored <= SIZES.max ? stored : SIZES.initial;
  } catch { return SIZES.initial; }
}
const two = (n: number) => String(n).padStart(2, '0');
function duration(ms: number): string {
  // `now` ticks once a second, so just after a start or reset it is behind the start time: show zero, not -1:-1:-1.
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${two(Math.floor(s / 3600))}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}

// `saving` is the save of the editor's unsaved text started with presenting; the notes reload once it settles, so notes
// typed just before Present are shown.
export function PresentNotes({ build, startPage, stale, slides, saving, onEnd }: { build: DeckBuild; startPage: number; stale: boolean; slides: Window | null; saving: Promise<unknown> | null; onEnd: (page: number) => void }) {
  const pageCount = build.pages.length;
  const [page, setPage] = useState(Math.max(1, Math.min(pageCount, startPage)));
  const [notes, setNotes] = useState<NoteMatch | null>(null);
  const [notesError, setNotesError] = useState('');
  const [limit, setLimit] = useState<number | null>(null);
  const [windowState, setWindowState] = useState<'open' | 'blocked' | 'closed'>(slides ? 'open' : 'blocked');
  const [size, setSize] = useState(readSize);
  const [started, setStarted] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const handle = useRef(slides);
  const channel = useRef<BroadcastChannel | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const loading = useRef(0);

  const mapped = !!build.mapped && build.frames.length > 0;
  const frames = build.frames;
  const frameIndex = mapped ? frameOfPage(frames, page) : page - 1;
  const frame = mapped ? frames[frameIndex] : null;
  const slideCount = mapped ? frames.length : pageCount;
  const body = mapped && notes ? notes.byFrame[frameIndex] : null;
  const html = useMemo(() => body ? renderNotes(body) : '', [body]);
  const next = mapped ? (frameIndex + 1 < frames.length ? plainTitle(frames[frameIndex + 1].title) || `slide ${frameIndex + 2}` : null)
    : page < pageCount ? `page ${page + 1}` : null;

  function post(message: PresentMessage) { channel.current?.postMessage(message); }
  // A move from either window: the timer starts on the first one.
  function follow(target: number) {
    setPage(target);
    setStarted(previous => previous ?? Date.now());
  }
  function move(target: number) {
    if (target === page) return;
    follow(target);
    post({ type: 'page', page: target });
  }

  const receive = useEffectEvent((message: PresentMessage) => {
    if (message.type === 'hello') { setWindowState('open'); post({ type: 'state', build, page }); }
    else if (message.type === 'page') { if (message.page !== page) follow(Math.max(1, Math.min(pageCount, message.page))); }
    else if (message.type === 'bye') setWindowState('closed');
  });
  useEffect(() => {
    const opened = new BroadcastChannel(channelName(currentProject(), build.id));
    channel.current = opened;
    opened.onmessage = event => receive(event.data as PresentMessage);
    return () => { opened.close(); channel.current = null; };
  }, [build.id]);

  // notes.md is read on start, after the save started with presenting, and whenever this window regains focus (the
  // author may have edited it elsewhere). A deck without the file has no notes, so the served template's example
  // heading is not reported as unmatched.
  const load = useEffectEvent(async () => {
    const token = ++loading.current;
    try {
      const file = await api<{ content: string; missing?: boolean }>('file?path=notes.md');
      if (token !== loading.current) return;
      setLimit(file.missing ? null : parseTimeLimit(file.content));
      if (mapped) setNotes(file.missing ? { byFrame: frames.map(() => null), unmatched: [] } : matchNotes(parseNotes(file.content), frames));
      setNotesError('');
    } catch (err) { if (token === loading.current) setNotesError((err as Error).message); }
  });
  useEffect(() => {
    let mounted = true;
    void load();
    void saving?.finally(() => { if (mounted) void load(); });
    const focus = () => void load();
    window.addEventListener('focus', focus);
    return () => { mounted = false; window.removeEventListener('focus', focus); };
  }, []);

  // Keys reach this view first and go no further, so the deck screen underneath never sees them and Space never scrolls.
  // F is the slides window's full-screen key and is ignored here; clicks do not advance, so notes can be selected.
  const keydown = useEffectEvent((event: KeyboardEvent) => {
    const action = presentAction(event);
    if (!action || action === 'fullscreen') return;
    event.preventDefault(); event.stopPropagation();
    move(presentPage(page, action, pageCount));
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => keydown(event);
    window.addEventListener('keydown', key, true);
    root.current?.focus({ preventScroll: true });
    const tick = setInterval(() => {
      setNow(Date.now());
      if (handle.current?.closed) setWindowState(previous => previous === 'open' ? 'closed' : previous);
    }, 1000);
    return () => { window.removeEventListener('keydown', key, true); clearInterval(tick); };
  }, []);

  // Each slide's notes start at the top.
  useEffect(() => { if (scroller.current) scroller.current.scrollTop = 0; }, [frameIndex]);

  function reopen() {
    const opened = openSlides(build, page);
    handle.current = opened;
    setWindowState(opened ? 'open' : 'blocked');
  }
  function resize(delta: number) {
    const value = Math.max(SIZES.min, Math.min(SIZES.max, size + delta));
    setSize(value);
    try { localStorage.setItem(SIZE_KEY, String(value)); } catch { /* The size still applies for this session. */ }
  }
  function end() {
    post({ type: 'end' });
    handle.current?.close();
    onEnd(page);
  }

  const unmatched = notes?.unmatched || [];
  const pace = limit === null ? 0 : paceSeconds(started === null ? 0 : now - started, frameIndex, slideCount, limit);
  return <div className="present-notes" role="dialog" aria-modal="true" aria-label="Presenter view" tabIndex={-1} ref={root}>
    <div className="present-bar">
      <span className="present-count" aria-label="Slide">{frameIndex + 1} / {slideCount}</span>
      <span className="present-title">{frame ? plainTitle(frame.title) : ''}</span>
      {frame && frame.last > frame.first && <span className="present-muted">step {page - frame.first + 1} / {frame.last - frame.first + 1}</span>}
      <span className="present-clock" aria-label="Time">{new Date(now).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
      <button className="present-elapsed" aria-label="Elapsed time (click to reset)" title="Elapsed time (click to reset)" onClick={() => setStarted(Date.now())}>{duration(started === null ? 0 : now - started)}</button>
      {limit !== null && <span className="present-pace" data-late={paceLate(pace) || undefined} aria-label={pace > 0 ? 'Behind the time budget' : 'Ahead of the time budget'} title={`${duration(limit * 1000)} over ${slideCount} slides: time behind (+) or ahead (\u2212) of an even pace`}>{formatPace(pace)}</span>}
    </div>
    {windowState !== 'open' && <div className="present-warning"><span>{windowState === 'blocked' ? 'The slides window was blocked.' : 'The slides window is closed.'}</span><Button variant="outline" size="sm" onClick={reopen}>Reopen slides</Button></div>}
    {!mapped && <p className="present-warning">Notes are unavailable: this build&apos;s frames could not be matched to the source.</p>}
    {stale && <p className="present-warning">Slides are from the last compile; newer edits are not shown.</p>}
    {notesError && <p className="present-warning">Notes could not be loaded: {notesError}</p>}
    {unmatched.length > 0 && <p className="present-warning present-unmatched" title={unmatched.join('\n')}>{unmatched.length} {unmatched.length === 1 ? 'note section matches' : 'note sections match'} no slide: {unmatched.join(', ')}</p>}
    <div className="present-body" ref={scroller} style={{ fontSize: `${size}px` }}>
      {body ? <div className="present-text" dangerouslySetInnerHTML={{ __html: html }} /> : mapped && notes ? <p className="present-empty">No notes for this slide</p> : null}
    </div>
    <div className="present-bar present-bar-bottom">
      <span className="present-title present-next">{next === null ? 'Last slide' : `Next: ${next}`}</span>
      <Button variant="outline" size="sm" aria-label="Smaller notes text" title="Smaller notes text" onClick={() => resize(-SIZES.step)} disabled={size <= SIZES.min}>A-</Button>
      <Button variant="outline" size="sm" aria-label="Larger notes text" title="Larger notes text" onClick={() => resize(SIZES.step)} disabled={size >= SIZES.max}>A+</Button>
      <Button size="sm" onClick={end}>End</Button>
    </div>
  </div>;
}
