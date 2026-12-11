import type {DeckBuild} from './deck.ts';

export type PresentAction = 'next' | 'prev' | 'first' | 'last' | 'fullscreen';

const KEYS: Record<string, PresentAction> = {
  ArrowRight: 'next',
  ArrowDown: 'next',
  ' ': 'next',
  PageDown: 'next',
  ArrowLeft: 'prev',
  ArrowUp: 'prev',
  PageUp: 'prev',
  Home: 'first',
  End: 'last',
  f: 'fullscreen',
  F: 'fullscreen',
};

/** Action for a key event with no modifiers held, or null. */
export function presentAction(event: {key: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean}): PresentAction | null {
  if (event.metaKey || event.ctrlKey || event.altKey) return null;
  return Object.hasOwn(KEYS, event.key) ? KEYS[event.key] : null;
}

/** The page after a move, clamped to 1..pageCount. */
export function presentPage(page: number, action: PresentAction, pageCount: number): number {
  const target =
    action === 'next' ? page + 1 :
    action === 'prev' ? page - 1 :
    action === 'first' ? 1 :
    action === 'last' ? pageCount :
    page;
  return Math.min(Math.max(target, 1), pageCount);
}

export type PresentMessage =
  | {type: 'hello'} // a slides window has (re)loaded and wants the state
  | {type: 'state'; build: DeckBuild; page: number} // the notes view's answer to hello
  | {type: 'page'; page: number} // either side moved
  | {type: 'end'} // the notes view ended presenting: the slides window closes
  | {type: 'bye'}; // the slides window is closing

export function channelName(project: string, buildId: string): string {
  return `folio-present:${project}:${buildId}`;
}

/** URL of the slides window, keeping the current project. */
export function slidesUrl(project: string, buildId: string, page: number): string {
  return `?${new URLSearchParams({project, present: buildId, page: String(page)})}`;
}
