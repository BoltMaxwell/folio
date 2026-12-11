import test from 'node:test';
import assert from 'node:assert/strict';
import {presentAction, presentPage, channelName, slidesUrl} from './present.ts';

const key = (k: string, mods: {metaKey?: boolean; ctrlKey?: boolean; altKey?: boolean} = {}) =>
  presentAction({key: k, metaKey: false, ctrlKey: false, altKey: false, ...mods});

test('keys map to actions', () => {
  for (const k of ['ArrowRight', 'ArrowDown', ' ', 'PageDown']) assert.equal(key(k), 'next', k);
  for (const k of ['ArrowLeft', 'ArrowUp', 'PageUp']) assert.equal(key(k), 'prev', k);
  assert.equal(key('Home'), 'first');
  assert.equal(key('End'), 'last');
  assert.equal(key('f'), 'fullscreen');
  assert.equal(key('F'), 'fullscreen');
  assert.equal(key('x'), null);
});
test('any of meta, ctrl or alt gives null', () => {
  assert.equal(key('ArrowRight', {metaKey: true}), null);
  assert.equal(key('ArrowRight', {ctrlKey: true}), null);
  assert.equal(key('f', {altKey: true}), null);
});
test('presentPage clamps and ignores fullscreen', () => {
  assert.equal(presentPage(1, 'prev', 9), 1);
  assert.equal(presentPage(9, 'next', 9), 9);
  assert.equal(presentPage(4, 'next', 9), 5);
  assert.equal(presentPage(4, 'prev', 9), 3);
  assert.equal(presentPage(4, 'first', 9), 1);
  assert.equal(presentPage(4, 'last', 9), 9);
  assert.equal(presentPage(4, 'fullscreen', 9), 4);
});
test('channelName', () => {
  assert.equal(channelName('p', 'b'), 'folio-present:p:b');
});
test('slidesUrl percent-encodes and round-trips', () => {
  const url = slidesUrl('my deck', 'b1', 3);
  assert.ok(url.startsWith('?'));
  assert.ok(!url.includes(' '));
  const q = new URLSearchParams(url.split('?')[1]);
  assert.equal(q.get('project'), 'my deck');
  assert.equal(q.get('present'), 'b1');
  assert.equal(q.get('page'), '3');
});
