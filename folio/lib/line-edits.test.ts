import {test} from 'node:test';
import assert from 'node:assert/strict';
import {renderTokens} from './refine.ts';
import {acceptAll, clearAll, finalText, groups, tally, tallyText, type Decisions, type Item} from './line-edits.ts';

function item(id: number, extra: Partial<Item> = {}): Item {
  return {id, sec: 'S', orig: `Orig ${id}.`, revised: false, applied: false, stale: false,
    options: [{model: 'sol', ref: `Sol ${id}.`, note: '', warnings: []}, {model: 'opus', ref: `Opus ${id}.`, note: '', warnings: []}],
    ...extra};
}
const none = (): Decisions => ({accepted: [], edits: {}, choices: {}});

test('cite chip keeps the citation key', () => {
  const tokens = renderTokens('a \\citep{x,y} b', {citeChip: true});
  const chip = tokens.find(t => t.html.includes('[2 refs]'));
  assert.ok(chip, JSON.stringify(tokens));
  assert.equal(chip.key, '\\citep{x,y}');
  assert.ok(renderTokens('\\cite{only}', {citeChip: true})[0].html.includes('[1 ref]'));
  assert.equal(renderTokens('\\cite{x}')[0].key, '[x]');
});

test('paper macros render their body under the macro name', () => {
  const tokens = renderTokens('\\guided works', {macros: {guided: 'guided search'}});
  assert.deepEqual(tokens.map(t => t.key), ['\\guided', 'works']);
  assert.ok(tokens[0].html.includes('guided search'));
  const loop = renderTokens('\\a', {macros: {a: '\\a'}});
  assert.equal(loop.length, 1);
  assert.ok(renderTokens('\\other', {macros: {guided: 'g'}})[0].html.includes('tex-macro'));
});

test('tally text', () => {
  const items = Array.from({length: 48}, (_, i) => item(i + 1, {applied: i === 47}));
  const d = {...none(), accepted: Array.from({length: 19}, (_, i) => i + 1), edits: {'1': 'x', '2': 'y'}};
  const t = tally(items, d);
  assert.deepEqual(t, {accepted: 19, total: 47, edited: 2, applied: 1});
  assert.equal(tallyText({...t, applied: 0}), '19 of 47 accepted, 2 edited');
  assert.equal(tallyText(t), '19 of 47 accepted, 2 edited, 1 applied');
});

test('final text prefers the edit, then the chosen option', () => {
  const it = item(3);
  assert.equal(finalText(it, none()), 'Sol 3.');
  assert.equal(finalText(it, {...none(), choices: {'3': 1}}), 'Opus 3.');
  assert.equal(finalText(it, {...none(), choices: {'3': 1}, edits: {'3': 'Mine.'}}), 'Mine.');
  assert.equal(finalText(it, {...none(), choices: {'3': 9}}), 'Sol 3.');
});

test('accept all and clear all skip applied and stale items', () => {
  const items = [item(1), item(2, {applied: true}), item(3, {stale: true}), item(4)];
  assert.deepEqual(acceptAll(items, {...none(), accepted: [4]}).accepted, [4, 1]);
  const cleared = clearAll({accepted: [1, 4], edits: {'1': 'x'}, choices: {'1': 1}});
  assert.deepEqual(cleared, {accepted: [], edits: {'1': 'x'}, choices: {'1': 1}});
});

test('groups are consecutive runs by section', () => {
  const g = groups([item(1, {sec: 'A'}), item(2, {sec: 'A'}), item(3, {sec: ''}), item(4, {sec: 'A'})]);
  assert.deepEqual(g.map(x => [x.sec, x.items.map(i => i.id)]), [['A', [1, 2]], ['Untitled', [3]], ['A', [4]]]);
});
