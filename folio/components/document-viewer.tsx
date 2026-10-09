'use client';
import { projectUrl } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { ArrowUpRight, ChevronLeft, ChevronRight, LoaderCircle, Minus, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { LatexPdf, type Build, type Target } from '@/components/latex-pdf';
import manual from '@/lib/solution-manual.json';
import { MANUAL_SOLUTION_EVENT, solutionForObjective } from '@/lib/manual-navigation';

type DocumentTab = 'manuscript' | 'manual';

// PDF zoom in percent of the pane width: +/- move by ZOOM_STEP, the box accepts any whole number in [ZOOM_MIN, ZOOM_MAX].
const ZOOM_STEP = 10, ZOOM_MIN = 10, ZOOM_MAX = 1000;
export const clampZoom = (value: number) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, value));

export function DocumentViewer({ build, building, stale, page, onPage, zoom, onZoom, scrollRef, onSelect, target }: {
  build: Build | null; building: boolean; stale: boolean;
  page: number; onPage: (page: number) => void; zoom: number; onZoom: (zoom: number) => void;
  scrollRef: RefObject<HTMLDivElement | null>;
  onSelect: (page: number, x: number, y: number) => void; target: Target | null;
}) {
  const [selection, setSelection] = useState<{ tab: DocumentTab; targetToken: number | undefined }>({ tab: 'manuscript', targetToken: target?.token });
  const tab = selection.tab;
  const [manualVisited, setManualVisited] = useState(false);
  const [manualPage, setManualPage] = useState(1);
  const [manualZoom, setManualZoom] = useState(100);
  const [manualTarget, setManualTarget] = useState<Target | null>(null);
  const manualJumpToken = useRef(0);
  const manualScroll = useRef<HTMLDivElement>(null);
  const positions = useRef({ manuscript: { top: 0, left: 0 }, manual: { top: 0, left: 0 } });
  const activeBuild = tab === 'manuscript' ? build : manual;
  const activePage = tab === 'manuscript' ? page : manualPage;
  const activeZoom = tab === 'manuscript' ? zoom : manualZoom;
  const setPage = tab === 'manuscript' ? onPage : setManualPage;
  const setZoom = tab === 'manuscript' ? onZoom : setManualZoom;
  const pageCount = activeBuild?.pages.length || 1;
  const pdfUrl = tab === 'manual' ? manual.pdfUrl : build ? projectUrl(`/latex-api/build/${build.id}/manuscript.pdf`) : null;
  const compileStatus = building ? 'Compiling saved source' : stale ? 'Changes not yet compiled' : 'PDF is up to date';

  // Only a new source jump selects the manuscript; revisiting a tab keeps its position.
  if (target && target.token !== selection.targetToken) {
    setSelection({ tab: 'manuscript', targetToken: target.token });
  }

  function selectTab(value: DocumentTab) {
    if (value === tab) return;
    const root = tab === 'manuscript' ? scrollRef.current : manualScroll.current;
    if (root) positions.current[tab] = { top: root.scrollTop, left: root.scrollLeft };
    if (value === 'manual') setManualVisited(true);
    setSelection(previous => ({ ...previous, tab: value }));
  }

  useLayoutEffect(() => {
    const root = tab === 'manuscript' ? scrollRef.current : manualScroll.current;
    if (root) root.scrollTo(positions.current[tab]);
  }, [tab, scrollRef]);

  function rememberPosition(value: DocumentTab, root: HTMLDivElement) {
    if (root.clientHeight) positions.current[value] = { top: root.scrollTop, left: root.scrollLeft };
  }

  const visitSolution = useEffectEvent((id: string) => {
    const solution = solutionForObjective(id);
    if (!solution) return;
    selectTab('manual');
    setManualPage(solution.page);
    setManualTarget({ page: solution.page, x: 0, y: solution.y, token: ++manualJumpToken.current });
  });
  useEffect(() => {
    const visit = (event: Event) => {
      if (event instanceof CustomEvent && typeof event.detail?.objectiveId === 'string') visitSolution(event.detail.objectiveId);
    };
    window.addEventListener(MANUAL_SOLUTION_EVENT, visit);
    return () => window.removeEventListener(MANUAL_SOLUTION_EVENT, visit);
  }, []);

  function navigate(number: number) {
    const next = Math.max(1, Math.min(pageCount, Math.trunc(number)));
    const root = tab === 'manuscript' ? scrollRef.current : manualScroll.current;
    const sheet = root?.querySelector<HTMLElement>(`[data-page="${next}"]`);
    if (root && sheet) {
      root.scrollTop += sheet.getBoundingClientRect().top - root.getBoundingClientRect().top - 16;
      setPage(next);
    }
  }

  return <Tabs className="pdf-pane pane document-tabs" aria-label="PDF documents" value={tab}
    onValueChange={value => { if (value === 'manuscript' || value === 'manual') selectTab(value); }}>
    <div className="pdf-commandbar">
      <TabsList className="document-tab-list" aria-label="Choose PDF document">
        <TabsTrigger value="manuscript" className="document-tab" title={`Compiled manuscript: ${compileStatus}`}>
          <span>Manuscript</span><span aria-label={compileStatus} className={`document-build-dot ${stale ? 'stale' : ''} ${building ? 'building' : ''}`} />
        </TabsTrigger>
        <TabsTrigger value="manual" className="document-tab" title="Solution manual: read-only reference">Solution manual</TabsTrigger>
      </TabsList>
      <div className="pdf-command-actions">
        <div className="pagination">
          <Button size="icon" variant="ghost" aria-label="Previous page" title="Previous page" onClick={() => navigate(activePage - 1)} disabled={activePage <= 1}><ChevronLeft /></Button>
          <input key={`${tab}-${activePage}`} aria-label="PDF page number" type="number" min={1} max={pageCount} defaultValue={activePage}
            onBlur={event => navigate(Number(event.target.value) || activePage)} onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur(); }} />
          <span>/ {activeBuild?.pages.length || '...'}</span>
          <Button size="icon" variant="ghost" aria-label="Next page" title="Next page" onClick={() => navigate(activePage + 1)} disabled={activePage >= pageCount}><ChevronRight /></Button>
        </div>
        <div className="zoom-tools">
          <Button size="icon" variant="ghost" aria-label="Zoom out" title="Zoom out" disabled={activeZoom <= ZOOM_MIN} onClick={() => setZoom(clampZoom(activeZoom - ZOOM_STEP))}><Minus /></Button>
          <input key={`${tab}-${activeZoom}`} aria-label="PDF zoom percent" title="Zoom percent: type a number and press Enter" type="number" min={ZOOM_MIN} max={ZOOM_MAX} step={ZOOM_STEP} defaultValue={activeZoom}
            onBlur={event => { const next = Math.round(Number(event.target.value)); setZoom(next > 0 ? clampZoom(next) : activeZoom); }}
            onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur(); if (event.key === 'Escape') { event.currentTarget.value = String(activeZoom); event.currentTarget.blur(); } }} />
          <span>%</span>
          <Button size="icon" variant="ghost" aria-label="Zoom in" title="Zoom in" disabled={activeZoom >= ZOOM_MAX} onClick={() => setZoom(clampZoom(activeZoom + ZOOM_STEP))}><Plus /></Button>
        </div>
        {pdfUrl && <a href={pdfUrl} target="_blank" rel="noreferrer" className="pdf-link" aria-label={tab === 'manual' ? 'Open the solution manual PDF' : 'Open the compiled PDF'} title={tab === 'manual' ? 'Open the solution manual PDF' : 'Open the compiled PDF'}><ArrowUpRight /></a>}
      </div>
    </div>
    <TabsContent value="manuscript" keepMounted ref={scrollRef} className="pdf-scroll document-panel" aria-label="Scroll manuscript and click text to edit" onScroll={event => rememberPosition('manuscript', event.currentTarget)}>
      {build ? <LatexPdf build={build} zoom={zoom} scrollRef={scrollRef} onPage={onPage} onSelect={onSelect} target={target} active={tab === 'manuscript'} />
        : <div className="first-build"><LoaderCircle className="spinning" /><h2>Preparing your manuscript</h2><p>The original files are unchanged.</p></div>}
    </TabsContent>
    <TabsContent value="manual" keepMounted ref={manualScroll} className="pdf-scroll document-panel" aria-label="Read-only solution manual" onScroll={event => rememberPosition('manual', event.currentTarget)}>
      {manualVisited && (manual.pages.length ? <LatexPdf build={manual} zoom={manualZoom} scrollRef={manualScroll} onPage={setManualPage} title="Solution manual" active={tab === 'manual'} target={manualTarget} /> : <div className="first-build"><h2>No reference PDF added</h2><p>Add your own read-only PDF using the import command in README.md.</p></div>)}
    </TabsContent>
  </Tabs>;
}
