'use client';
// The deck screen. Its editing state (open, save, autosave, local recovery, version conflict, reload poll, compile and
// status poll) is copied from LatexStudio in app/page.tsx rather than shared, so the paper screen stays untouched
// (notes/006-deck-mode.md, "Decisions after review"). A fix to that logic has to be made in both places.
import { api, currentProject, projectUrl } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { Braces, Check, ChevronLeft, ChevronRight, Download, FileCode2, Info, LoaderCircle, Moon, Presentation, RefreshCw, Sun, ArrowUpRight } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { LatexEditor } from '@/components/latex-editor';
import { PaperSwitcher } from '@/components/paper-switcher';
import { DeckSlide, DeckStrip } from '@/components/deck-slide';
import { PresentNotes, openSlides } from '@/components/present-notes';
import { type DeckBuild, frameAtCursor, frameOfPage, lineOfFrame, stepPage } from '@/lib/deck';

type SourceFile = { path: string; label: string };
type Source = { path: string; content: string; version: string; projectRevision?: string; files?: SourceFile[] };
type Status = { building: boolean; error: string; log: string; latest: DeckBuild | null; projectRevision: string; files: SourceFile[]; path: string; initialFile: string };
type Jump = { path: string; line: number; exact?: boolean; stale?: boolean };
// Own key prefixes, so a deck's drafts and preferences never share a key with a paper's.
const BACKUP = () => 'folio-deck-source:' + currentProject() + ':';
const PREFS = () => 'folio-deck-prefs:' + currentProject();
type Prefs = { file?: string };
function readPrefs(): Prefs { try { return JSON.parse(localStorage.getItem(PREFS()) || '{}'); } catch { return {}; } }
function writePrefs(patch: Prefs) { try { localStorage.setItem(PREFS(), JSON.stringify({ ...readPrefs(), ...patch })); } catch { /* Storage unavailable. */ } }
const FIGURE = /\.(png|jpe?g|pdf|eps)$/i;

// lib/paper-project's api with the paper screen's 15 s timeout, so a stalled server never leaves a save pending forever.
async function call<T>(path: string, body?: unknown): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error('The local editor did not respond within 15 seconds. Your source buffer is retained; try again.')), 15000); });
  try { return await Promise.race([api<T>(path, body), timeout]); } finally { clearTimeout(timer); }
}
function base64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve((reader.result as string).replace(/^data:[^,]*,/, ''));
    reader.onerror = () => reject(reader.error || new Error('Could not read ' + file.name));
    reader.readAsDataURL(file);
  });
}

export function DeckStudio() {
  const [status, setStatus] = useState<Status | null>(null);
  const [source, setSource] = useState<Source>({ path: 'main.tex', content: '', version: '' });
  const [loaded, setLoaded] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [saveStatus, setSaveStatus] = useState('Connecting');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('Click a slide or thumbnail to edit its source.');
  const [dropped, setDropped] = useState('');
  const [dragging, setDragging] = useState(false);
  const [dark, setDark] = useState(false);
  const [page, setPage] = useState(1);
  const [split, setSplit] = useState(50);
  const [logs, setLogs] = useState(false);
  const [mobile, setMobile] = useState('source');
  const [cursor, setCursor] = useState({ line: 1, column: 1 });
  const [jump, setJump] = useState<{ line: number; token: number } | null>(null);
  const [recovery, setRecovery] = useState<Source | null>(null);
  const [syncBusy, setSyncBusy] = useState(false);
  // Present mode, pinned to the build and page captured at the click; `slides` is null when the popup was blocked.
  // `saving` is the save of unsaved editor text started at the click, so the notes view can reload notes.md after it.
  const [presenting, setPresenting] = useState<{ build: DeckBuild; page: number; slides: Window | null; saving: Promise<boolean> | null } | null>(null);
  const state = useRef({ path: 'main.tex', content: '', saved: '', version: '', loaded: false });
  const saving = useRef<Promise<boolean> | null>(null);
  const loading = useRef(0);
  const wasBuilding = useRef(false);
  const workspace = useRef<HTMLDivElement>(null);

  const build = status?.latest || null;
  const frames = build?.frames || [];
  const mapped = !!build?.mapped && frames.length > 0;
  const pageCount = build?.pages.length || 0;
  const shownPage = Math.max(1, Math.min(pageCount || 1, page));
  const frameIndex = mapped ? frameOfPage(frames, shownPage) : shownPage - 1;
  const frame = mapped ? frames[frameIndex] : null;
  const slideCount = mapped ? frames.length : pageCount;

  function retain(text: string) {
    try { localStorage.setItem(BACKUP() + state.current.path, JSON.stringify({ path: state.current.path, content: text, version: state.current.version })); }
    catch { /* Disk autosave is independent of browser recovery storage. */ }
  }
  function edit(text: string) {
    if (!state.current.loaded || recovery) return;
    state.current.content = text; setSource(previous => ({ ...previous, content: text }));
    setSaveStatus(text === state.current.saved ? 'Saved' : 'Unsaved changes'); retain(text);
  }
  async function save(): Promise<boolean> {
    if (!state.current.loaded || recovery) return false;
    if (saving.current) { if (!(await saving.current)) return false; return save(); }
    if (state.current.saved === state.current.content) return true;
    const submitted = { path: state.current.path, content: state.current.content, version: state.current.version };
    setSaveStatus('Saving');
    const request = (async () => {
      try {
        const saved = await call<Source>('file', submitted);
        state.current.version = saved.version; state.current.saved = submitted.content;
        setStatus(previous => previous ? { ...previous, projectRevision: saved.projectRevision || previous.projectRevision, files: saved.files || previous.files } : previous);
        setError('');
        if (state.current.content === submitted.content) {
          setSaveStatus('Saved');
          try { localStorage.removeItem(BACKUP() + submitted.path); } catch { /* Optional cache. */ }
        } else { setSaveStatus('Unsaved changes'); retain(state.current.content); }
        return true;
      } catch (err) { setSaveStatus('Not saved'); setError((err as Error).message); return false; }
    })();
    saving.current = request;
    try { return await request; } finally { saving.current = null; }
  }
  async function openFile(path: string, line?: number): Promise<boolean> {
    const token = ++loading.current;
    if (state.current.loaded && !(await save())) return false;
    if (token !== loading.current) return false;
    setSwitching(true);
    try {
      const file = await call<Source>('file?path=' + encodeURIComponent(path));
      if (token !== loading.current) return false;
      if (state.current.loaded && state.current.content !== state.current.saved) {
        setError('You edited while the source was loading. Your edits are retained; click the slide again after saving.');
        return false;
      }
      const previous = state.current;
      state.current = { ...file, saved: file.content, loaded: true };
      writePrefs({ file: path });
      setSource(file); setLoaded(true); setSaveStatus('Saved'); setError(''); setRecovery(null);
      try {
        const local = JSON.parse(localStorage.getItem(BACKUP() + path) || 'null');
        const alreadySaved = previous.loaded && previous.path === path &&
          local?.version === previous.version && local?.content === previous.saved;
        if (local && typeof local.content === 'string' && local.content !== file.content && !alreadySaved) {
          setRecovery(local);
          setNotice('Choose whether to recover your browser text before jumping to the slide source.');
          return false;
        }
      } catch { /* Invalid optional recovery entry is ignored. */ }
      setJump(line ? { line, token: Date.now() } : null);
      setCursor({ line: line || 1, column: 1 });
      return true;
    } catch (err) { setError((err as Error).message); return false; }
    finally { if (token === loading.current) setSwitching(false); }
  }
  async function refresh() {
    try { setStatus(await call<Status>('status')); } catch (err) { setError((err as Error).message); }
  }
  useEffect(() => {
    void call<Status>('status').then(current => {
      const prefs = readPrefs();
      setStatus(current);
      void openFile(prefs.file && current.files.some(file => file.path === prefs.file) ? prefs.file : current.initialFile);
    }).catch(err => setError((err as Error).message));
    try { setDark(localStorage.getItem('folio-latex-theme-v3') === 'dark'); } catch { /* Default light. */ }
  }, []);
  // The agent's saves reach the open buffer here when it has no unsaved edits. No compile follows.
  useEffect(() => {
    const timer = setInterval(async () => {
      const before = state.current;
      if (!before.loaded || saving.current || before.content !== before.saved || recovery || switching) return;
      try {
        const file = await call<Source>('file?path=' + encodeURIComponent(before.path));
        if (state.current !== before || saving.current || before.content !== before.saved || file.version === before.version) return;
        state.current = {...file, saved:file.content, loaded:true};
        setSource(file); setSaveStatus('Saved');
        setNotice('Loaded a newer saved version of this deck.');
        void refresh();
      } catch { /* Keep the current editor buffer when the server is offline. */ }
    }, 2000);
    return () => clearInterval(timer);
  }, [recovery, switching]);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);
  const autosave = useEffectEvent(() => { void save(); });
  useEffect(() => {
    if (!loaded || recovery) return;
    const timer = setTimeout(autosave, 900);
    return () => clearTimeout(timer);
  }, [source.content, loaded, recovery]);
  useEffect(() => {
    if (!status?.building) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try { const next = await call<Status>('status'); if (!stopped) setStatus(next); }
      catch (err) { if (!stopped) setError((err as Error).message); }
      if (!stopped) timer = setTimeout(poll, 1300);
    };
    timer = setTimeout(poll, 1300);
    return () => { stopped = true; clearTimeout(timer); };
  }, [status?.building]);
  useEffect(() => {
    if (wasBuilding.current && status && !status.building && !status.error && status.latest) {
      setNotice(`Compiled in ${status.latest.seconds}s. Click a slide to edit its source.`);
    }
    wasBuilding.current = !!status?.building;
  }, [status?.building]);
  async function compile() {
    if (!(await save())) return;
    try { setStatus(await call<Status>('compile', {})); setNotice('Compiling the saved source. You can keep writing.'); }
    catch (err) { setError((err as Error).message); }
  }
  function step(delta: 1 | -1) {
    if (pageCount) setPage(stepPage(frames, shownPage, delta, pageCount));
  }
  // While presenting, the notes view owns the keyboard; neither handler acts, and save and compile are swallowed so the
  // browser's own Save Page never opens.
  const keyboard = useEffectEvent((event: KeyboardEvent) => {
    const saveKey = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's';
    const compileKey = (event.metaKey || event.ctrlKey) && event.key === 'Enter';
    if (presenting) { if (saveKey || compileKey) { event.preventDefault(); event.stopPropagation(); } return; }
    if (saveKey) { event.preventDefault(); event.stopPropagation(); void save(); }
    if (compileKey) { event.preventDefault(); event.stopPropagation(); void compile(); }
  });
  // Arrow keys walk the slides only when focus is outside the editor, form fields, dialogs and the splitter.
  const arrows = useEffectEvent((event: KeyboardEvent) => {
    if (presenting) return;
    if ((event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey || event.defaultPrevented) return;
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest('.cm-editor, input, select, textarea, [contenteditable], [role=dialog], [role=separator]')) return;
    event.preventDefault();
    step(event.key === 'ArrowRight' ? 1 : -1);
  });
  // Leaving asks first with unsaved text, or during a talk (the slides window keeps working; Present again reconnects).
  const leave = useEffectEvent((event: BeforeUnloadEvent) => {
    if (state.current.content !== state.current.saved || presenting) { event.preventDefault(); event.returnValue = ''; }
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => keyboard(event);
    const walk = (event: KeyboardEvent) => arrows(event);
    const unload = (event: BeforeUnloadEvent) => leave(event);
    // Capture our compile shortcut before CodeMirror's default insert-blank-line binding.
    window.addEventListener('keydown', key, true); window.addEventListener('keydown', walk); window.addEventListener('beforeunload', unload);
    return () => { window.removeEventListener('keydown', key, true); window.removeEventListener('keydown', walk); window.removeEventListener('beforeunload', unload); };
  }, []);
  async function fromSlide(number: number, x: number, y: number) {
    if (!status?.latest) { setNotice('The compiled slides are not connected yet. Use Reconnect, then click the slide again.'); return; }
    if (syncBusy) return;
    setSyncBusy(true);
    setNotice('Finding the slide in your LaTeX source...');
    try {
      if (!(await save())) {
        setNotice('Slide navigation is paused because the source could not be saved. Resolve the save or recovery message above; your text is retained.');
        return;
      }
      const match = await call<Jump>(`inverse?build=${status.latest.id}&page=${number}&x=${x}&y=${y}`);
      if (!(await openFile(match.path, match.line))) return;
      setMobile('source'); setError('');
      setNotice(`${match.path} · line ${match.line}${match.stale ? ' · adjusted for edits since the last compile' : ' · SyncTeX match'}`);
    } catch (err) { setNotice((err as Error).message); setError((err as Error).message); }
    finally { setSyncBusy(false); }
  }
  // A click on the large slide. Beamer's SyncTeX records only each frame's \end{frame}, so a mapped build jumps to the
  // clicked frame's start the way a thumbnail pick does, keeping the shown step; inverse SyncTeX serves unmapped builds.
  function slideClicked(number: number, x: number, y: number) {
    if (mapped && build) void toFrame(frameOfPage(frames, number));
    else void fromSlide(number, x, y);
  }
  async function pick(index: number) {
    if (!build) return;
    if (!mapped) { setPage(index + 1); void fromSlide(index + 1, 0.5, 0.5); return; }
    const target = frames[index];
    if (!target) return;
    setPage(target.last);
    await toFrame(index);
  }
  // Move the editor to built frame `index`'s \begin{frame} line (mapped builds), opening its file when needed.
  async function toFrame(index: number) {
    const target = frames[index];
    if (!target?.file) return;
    if (target.file !== state.current.path && !(await openFile(target.file))) return;
    const line = lineOfFrame(frames, index, state.current.path, state.current.content);
    if (line === null) { setNotice(`Slide ${index + 1} is not in the source as edited; compile to refresh the slides.`); return; }
    setJump({ line, token: Date.now() }); setCursor({ line, column: 1 }); setMobile('source');
    setNotice(`${target.file} · line ${line} · slide ${index + 1}`);
  }
  function moved(line: number, column: number) {
    setCursor({ line, column });
    if (!mapped) return;
    const index = frameAtCursor(frames, state.current.path, state.current.content, line);
    if (index !== null && index !== frameIndex) setPage(frames[index].last);
  }
  async function drop(event: React.DragEvent<HTMLElement>) {
    event.preventDefault(); setDragging(false);
    const files = [...event.dataTransfer.files];
    if (!files.length) return;
    const messages: string[] = [];
    let existing: string[] = [];
    try { existing = (await call<{ path: string }[]>('figures')).map(figure => figure.path); } catch { /* The upload itself reports a duplicate. */ }
    for (const file of files) {
      const path = 'figures/' + file.name;
      if (!FIGURE.test(file.name)) { messages.push(`${file.name}: drop a png, jpg, jpeg, pdf or eps file`); continue; }
      if (existing.includes(path)) { messages.push(`${path} already exists`); continue; }
      try {
        await call('figures/upload', { name: file.name, data: await base64(file) });
        messages.push(`Saved ${path}`); existing.push(path);
      } catch (err) {
        // The route answers a duplicate name with a misleading 503 ("File exists").
        messages.push(/exists/i.test((err as Error).message) ? `${path} already exists` : `${path}: ${(err as Error).message}`);
      }
    }
    setDropped(messages.join(' · ')); setNotice(messages.join(' · '));
  }
  useEffect(() => {
    if (!dropped) return;
    const timer = setTimeout(() => setDropped(''), 8000);
    return () => clearTimeout(timer);
  }, [dropped]);
  // The slides window opens here, first, inside the click, so popup blockers allow it and a dev double-mount cannot open
  // two. Unsaved text is saved next, so notes typed within the autosave delay reach the notes view.
  function present() {
    if (!build || !pageCount) return;
    const slides = openSlides(build, shownPage);
    const saving = state.current.content !== state.current.saved ? save() : null;
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    setPresenting({ build, page: shownPage, slides, saving });
  }
  function toggleTheme() {
    setDark(!dark);
    try { localStorage.setItem('folio-latex-theme-v3', dark ? 'light' : 'dark'); } catch { /* Session preference still works. */ }
  }
  function resize(event: React.PointerEvent<HTMLDivElement>) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId) || !workspace.current) return;
    const rect = workspace.current.getBoundingClientRect();
    setSplit(Math.max(28, Math.min(68, (event.clientX - rect.left) / rect.width * 100)));
  }
  // The editor has unsaved edits, or saved ones `compiled` was not built from (the Download label and the notes view's stale line).
  const editedSince = (compiled: DeckBuild | null) => saveStatus !== 'Saved' || compiled?.revision !== status?.projectRevision;
  const dirty = editedSince(build);
  const downloadLabel = !build ? 'Download PDF (compile first)' : dirty ? 'Download PDF (last compile, older than your edits)' : 'Download PDF';
  const presentLabel = pageCount ? 'Present' : 'Present (compile first)';
  const compileStatus = status?.building ? 'Compiling saved source' : dirty ? 'Changes not yet compiled' : 'Slides are up to date';
  return <><main className={`latex-studio deck-studio ${dragging ? 'deck-dragging' : ''}`} inert={!!presenting}
    onDragOver={event => { if (event.dataTransfer.types.includes('Files')) { event.preventDefault(); setDragging(true); } }}
    onDragLeave={event => { if (event.currentTarget === event.target || !event.relatedTarget) setDragging(false); }}
    // Capture phase, so a file drop never reaches CodeMirror, which would paste any text-like file (an EPS, a .txt) into
    // the source. A drag without files (moving text inside the editor) passes through untouched.
    onDropCapture={event => { if (event.dataTransfer.types.includes('Files')) { event.stopPropagation(); void drop(event); } }}>
    <header className="studio-header"><div className="wordmark"><span className="logo"><Braces /></span><span>Folio <span className="product">/ Deck</span></span></div><PaperSwitcher onSave={save} path={source.path} onReload={()=>openFile(state.current.path)} /><div className="header-actions"><Button variant="ghost" size="icon" className="theme-button" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={toggleTheme}>{dark ? <Sun /> : <Moon />}</Button>{build ? <Button variant="ghost" size="icon" className="theme-button" aria-label={downloadLabel} title={downloadLabel} nativeButton={false} render={<a href={projectUrl(`/latex-api/build/${build.id}/manuscript.pdf?download=1`)} download />}><Download /></Button> : <Button variant="ghost" size="icon" className="theme-button" aria-label={downloadLabel} title={downloadLabel} disabled><Download /></Button>}<Button variant="ghost" size="icon" className="theme-button" aria-label={presentLabel} title={presentLabel} onClick={present} disabled={!pageCount}><Presentation /></Button><Button className="compile-button" onClick={compile} disabled={!loaded || status?.building || !!recovery}><RefreshCw className={status?.building ? 'spinning' : ''} />{status?.building ? 'Compiling' : 'Recompile'}<kbd>⌘ ↵</kbd></Button></div></header>
    <nav className="mobile-tabs" aria-label="Workspace pane"><button onClick={() => setMobile('pdf')} aria-pressed={mobile === 'pdf'}><Presentation />Slides</button><button onClick={() => setMobile('source')} aria-pressed={mobile === 'source'}><FileCode2 />Source</button></nav>
    <div className="studio-workbench">
    <div className="latex-workspace" ref={workspace} data-mobile={mobile} style={{ '--split': `${split}%` } as React.CSSProperties}>
      <section className="source-pane pane" aria-label="LaTeX source">
        <div className="source-heading source-commandbar">
          <div className="file-selector"><FileCode2 /><select aria-label="Choose deck source file" title={source.path} value={source.path} disabled={switching || !!recovery} onChange={event => void openFile(event.target.value)}>{(status?.files.some(file => file.path === source.path) ? status.files : [...(status?.files || []), { path: source.path, label: source.path }]).map(file => <option key={file.path} value={file.path} title={file.path}>{file.label}</option>)}</select></div>
        </div>
      {error && <div className="notice error-notice"><p>{error}</p><button onClick={() => void save()}>Retry save</button><button onClick={() => void refresh()}>Reconnect</button></div>}
      {recovery && <div className="notice"><p>This browser has unsaved text for {source.path}.</p><button onClick={() => { const text = recovery.content; setRecovery(null); state.current.content = text; setSource(previous => ({ ...previous, content: text })); setSaveStatus('Unsaved changes'); retain(text); }}>Recover my text</button><button onClick={() => { localStorage.removeItem(BACKUP() + source.path); setRecovery(null); }}>Use saved source</button></div>}
      <output className="sr-only">{notice}</output>
      <LatexEditor path={source.path} content={source.content} disabled={!loaded || switching || !!recovery} dark={dark} jump={jump} onChange={edit} onCursor={moved} />
      <footer className="pane-footer source-footer compact-source-footer">
        <span className={`save-state ${saveStatus === 'Not saved' ? 'failed' : ''}`}>{saveStatus === 'Saved' ? <Check /> : <span className="save-dot" />}{saveStatus}</span>
        <span className="cursor-position">Ln {cursor.line}, Col {cursor.column}</span>
        <details className="navigation-notice"><summary title={notice} aria-label={`Navigation status: ${notice}`}>{syncBusy ? <LoaderCircle className="spinning" /> : <Info />}<span>{syncBusy ? 'Finding...' : 'Navigation'}</span></summary><div className="navigation-popover">{notice}</div></details>
        <button className={status?.error ? 'failed' : ''} onClick={() => setLogs(!logs)}>{status?.error ? 'Build error' : 'Build log'}</button>
      </footer>
      {(logs || status?.error) && <div className="build-log"><div><span>{status?.error ? 'Compilation failed. Last successful slides retained.' : 'Compiler output'}</span><button onClick={() => setLogs(false)} disabled={!!status?.error}>Close</button></div><pre>{status?.log || 'No compiler output yet.'}</pre></div>}
      </section>
      <div className="splitter" role="separator" aria-label="Resize source and slide panes" aria-orientation="vertical" aria-valuenow={Math.round(split)} aria-valuemin={28} aria-valuemax={68} tabIndex={0} onPointerDown={event => event.currentTarget.setPointerCapture(event.pointerId)} onPointerMove={resize} onKeyDown={event => { if (event.key === 'ArrowLeft') setSplit(Math.max(28, split - 2)); if (event.key === 'ArrowRight') setSplit(Math.min(68, split + 2)); }}><span /></div>
      <section className="pdf-pane pane deck-pane" aria-label="Slides">
        <div className="pdf-commandbar">
          <div className="pdf-document-status"><Presentation /><span className="pane-caption">Slides</span><span aria-label={compileStatus} title={compileStatus} className={`document-build-dot ${dirty ? 'stale' : ''} ${status?.building ? 'building' : ''}`} /></div>
          <div className="pdf-command-actions">
            <div className="pagination deck-counter">
              <Button size="icon" variant="ghost" aria-label="Previous step" title="Previous step (←)" onClick={() => step(-1)} disabled={!pageCount || shownPage <= 1}><ChevronLeft /></Button>
              <span aria-label="Slide" className="deck-count">{build && slideCount ? `${frameIndex + 1} / ${slideCount}` : '– / –'}</span>
              {frame && frame.last > frame.first && <span className="deck-step">step {shownPage - frame.first + 1} / {frame.last - frame.first + 1}</span>}
              <Button size="icon" variant="ghost" aria-label="Next step" title="Next step (→)" onClick={() => step(1)} disabled={!pageCount || shownPage >= pageCount}><ChevronRight /></Button>
            </div>
            {build && <a href={projectUrl(`/latex-api/build/${build.id}/manuscript.pdf`)} target="_blank" rel="noreferrer" className="pdf-link" aria-label="Open the compiled PDF" title="Open the compiled PDF"><ArrowUpRight /></a>}
          </div>
        </div>
        {build && pageCount ? <>
          <DeckSlide build={build} page={shownPage} onSelect={slideClicked} />
          <DeckStrip build={build} current={frameIndex} onPick={index => void pick(index)} />
        </> : <div className="deck-empty first-build">{status?.building ? <><LoaderCircle className="spinning" /><h2>Preparing your slides</h2><p>The first compile takes a few seconds.</p></> : <><Presentation /><h2>No slides yet</h2><p>{status?.error ? 'The last compile failed; see the build log.' : 'Compile (⌘ ↵) to see the slides.'}</p></>}</div>}
        {dropped && <output className="deck-drop-status">{dropped}</output>}
      </section>
    </div>
    </div>
  </main>
  {presenting && <PresentNotes build={presenting.build} startPage={presenting.page} slides={presenting.slides}
    stale={editedSince(presenting.build)} saving={presenting.saving}
    onEnd={endPage => { setPresenting(null); setPage(endPage); }} />}
  </>;
}
