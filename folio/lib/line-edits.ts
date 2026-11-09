// Line edits: data shapes and pure helpers for the full-file review screen.

export type Option = {model: string; ref: string; note: string; warnings: string[]};
export type Item = {id: number; sec: string; orig: string; options: Option[]; revised: boolean; applied: boolean; stale: boolean};
export type Decisions = {accepted: number[]; edits: Record<string, string>; choices: Record<string, number>};
export type Job = {status: 'running' | 'complete' | 'failed' | 'cancelled'; model: string; error: string};
export type Submission = {version: number; accepted: number[]; edits: Record<string, string>; text: Record<string, string>;
  applied: number[]; stale: number[]; submittedAt: string};
export type Session = {path: string; version: string; created: number; status: Job['status']; error?: string; effort: string;
  mode?: 'all' | 'undecided'; jobs: Record<string, Job>; dropped: {style: number; unmatched: number}; items: Item[];
  decisions: Decisions; submissions: Submission[]; macros?: Record<string, string>};
export type Tally = {accepted: number; total: number; edited: number; applied: number};

export function finalText(item: Item, decisions: Decisions): string {
  const edit = decisions.edits[String(item.id)];
  if (typeof edit === 'string') return edit;
  const choice = decisions.choices[String(item.id)] ?? 0;
  return (item.options[choice] ?? item.options[0])?.ref ?? item.orig;
}

const open = (item: Item) => !item.applied;

export function tally(items: Item[], decisions: Decisions): Tally {
  const live = new Set(items.filter(open).map(i => i.id));
  return {
    accepted: decisions.accepted.filter(id => live.has(id)).length,
    total: live.size,
    edited: Object.keys(decisions.edits).filter(id => live.has(Number(id))).length,
    applied: items.length - live.size,
  };
}

export function tallyText(t: Tally): string {
  return `${t.accepted} of ${t.total} accepted, ${t.edited} edited` + (t.applied > 0 ? `, ${t.applied} applied` : '');
}

export function groups(items: Item[]): {sec: string; items: Item[]}[] {
  const out: {sec: string; items: Item[]}[] = [];
  for (const item of items) {
    const sec = item.sec.trim() || 'Untitled';
    const last = out[out.length - 1];
    if (last && last.sec === sec) last.items.push(item);
    else out.push({sec, items: [item]});
  }
  return out;
}

export function acceptAll(items: Item[], decisions: Decisions): Decisions {
  const add = items.filter(i => !i.applied && !i.stale && !decisions.accepted.includes(i.id)).map(i => i.id);
  return {...decisions, accepted: [...decisions.accepted, ...add]};
}

export function clearAll(decisions: Decisions): Decisions {
  return {...decisions, accepted: []};
}
