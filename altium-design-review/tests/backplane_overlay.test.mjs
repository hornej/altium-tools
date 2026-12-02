import test from 'node:test';
import assert from 'node:assert/strict';
import {overlay} from '../scripts/backplane_overlay.mjs';

const revisions = {base:'0123456789', head:'123456789a'};
const chunk = (bytes, mode = 2) => ({l:1, c:42, a:255, m:mode, w:6, d:Uint8Array.from(bytes)});
const frame = (...chunks) => ({box:[0,0,40,40], cs:chunks});

test('cross-probe indexes and chunk boundaries do not change visible circle geometry', () => {
    // Circles omit the vertex count. Deltas persist within each chunk.
    const base = frame(chunk([0,20,20, 1,4,0]));
    const head = frame(chunk([9,20,20]), chunk([4,24,20]));
    assert.deepEqual(overlay(base, head, 'PCB', revisions).counts, {shared:2, removed:0, added:0});
});

test('an individual moved pad shape has one removal and one addition', () => {
    const {counts, svg} = overlay(frame(chunk([0,20,20])), frame(chunk([0,24,20])), 'PCB', revisions);
    assert.deepEqual(counts, {shared:0, removed:1, added:1});
    assert.match(svg, /cx="10" cy="10"/);
    assert.match(svg, /cx="12" cy="10"/);
});

test('duplicate primitives retain their multiplicity and truncated point data is rejected', () => {
    const polygon = chunk([0,3,0,0, 4,0, 3,4], 0);
    assert.deepEqual(overlay(frame(polygon, polygon), frame(polygon), 'Sheet', revisions).counts,
                     {shared:1, removed:1, added:0});
    assert.throws(() => overlay(frame(chunk([0,2,0], 1)), frame(), 'Sheet', revisions), /Truncated/);
});
