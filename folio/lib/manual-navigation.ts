import manual from './solution-manual.json';

export const MANUAL_SOLUTION_EVENT = 'folio:read-objective-solution';
type Solution = { section: number; page: number; y: number; title: string };
const solutions: Record<string, Solution> = manual.objectives;

export function solutionForObjective(id: string) {
  return Object.hasOwn(solutions, id) ? solutions[id] : null;
}

// A read-only bridge between sibling panes; it never calls the source/board APIs.
export function requestObjectiveSolution(id: string, target: EventTarget = window): boolean {
  if (!solutionForObjective(id)) return false;
  target.dispatchEvent(new CustomEvent(MANUAL_SOLUTION_EVENT, { detail: { objectiveId: id } }));
  return true;
}
