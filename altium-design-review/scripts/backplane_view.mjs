// Attach the disposable revision checkouts to an isolated Backplane hub and exercise its real viewers.
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import {overlay} from './backplane_overlay.mjs';

const [runtime, bundle, credential, port, probeRef] = process.argv.slice(2);
const {decode} = await import(pathToFileURL(path.join(runtime, 'api/test/wire.mjs')));
const {cbor} = await import(pathToFileURL(path.join(runtime, 'api/scripts/lat/cbor.ts')));
const token = (await readFile(credential, 'utf8')).trim();
const review = JSON.parse(await readFile(path.join(bundle, 'review.json'), 'utf8'));
const ws = new WebSocket('ws://127.0.0.1:' + port + '/ws?token=' + encodeURIComponent(token));
ws.binaryType = 'arraybuffer';
const replies = new Map();
const plots = new Map();
let counter = 0;
let lastError = '';
ws.addEventListener('message', e => {
    try {
        let decoded = decode(e.data);
        // Plot payloads carry CBOR byte strings. Backplane's JSON-message decoder
        // intentionally skips those; its binary decoder preserves the geometry.
        if (!decoded) {
            const binary = cbor(new Uint8Array(e.data));
            if (binary?.[1] === 'plot') decoded = {...binary, t:'plot', key:binary[31]};
        }
        for (const f of Array.isArray(decoded) ? decoded : [decoded]) {
            if (f?.t === 'reply') replies.set(f.id, f);
            if (f?.t !== 'plot' || !f.key) continue;
            if (f.none) plots.set(f.key, {error: f.none});
            if (f.cs?.length) plots.set(f.key, {chunks:f.cs.length, drawing:f});
            if (f.n > 0 && f.mesh?.length && !f.part) plots.set(f.key, {triangles: f.n});
        }
    } catch (err) { lastError = err.message; }
});
ws.addEventListener('error', () => {lastError = 'WebSocket error';});
async function until(fn, target, seconds = 30) {
    const end = Date.now() + 1000 * seconds;
    while (Date.now() < end) {
        const v = fn();
        if (v) return v;
        if (lastError || ws.readyState === WebSocket.CLOSED) break;
        await delay(80);
    }
    throw new Error('Backplane did not return ' + target + (lastError ? ' (' + lastError + ')' : ''));
}
async function rpc(method, params) {
    const id = ++counter;
    ws.send(JSON.stringify({id, m:method, p:params}));
    const response = await until(() => replies.get(id), method);
    replies.delete(id);
    if (!response.ok) throw new Error(method + ': ' + JSON.stringify(response.error ?? response.result));
    return response.result;
}
try {
    await until(() => ws.readyState === WebSocket.OPEN, 'connection');
    const results = {};
    const drawings = {base:{}, head:{}};
    for (const side of ['base', 'head']) {
        const root = path.join(bundle, side, path.dirname(review.project)).replaceAll('\\', '/');
        await rpc('project.add', {path:root, title:side + ' ' + review.revisions[side].slice(0, 9)});
        results[side] = {};
        const settings = JSON.parse(await readFile(path.join(root, '.backplane.json'), 'utf8'));
        const sheet = settings.schematic ? path.resolve(root, settings.schematic).replaceAll('\\', '/') : '';
        const {keys} = await rpc('kicad.watch', {kind:'split', root, path:sheet, fresh:true});
        for (const [prefix, kind] of [['0|','board'], ['1|','schematic'], ['2|','3d']]) {
            const key = keys.find(k => k.startsWith(prefix));
            if (!key) throw new Error('Missing ' + kind + ' source for ' + root);
            const plot = await until(() => plots.get(key), kind + ' geometry on ' + side, 40);
            if (plot.error) throw new Error(kind + ': ' + plot.error);
            const {drawing, ...counts} = plot;
            results[side][kind] = {...counts, key};
            if (drawing) drawings[side][kind] = drawing;
            if (probeRef && drawing) {
                const {matches} = await rpc('kicad.probe', {key, name:'ref', value:probeRef});
                results[side][kind].probe = {ref:probeRef, pieces:matches.length};
            }
        }
    }
    const overlays = {};
    for (const [kind, title] of [['board', 'Board'], ['schematic', 'Schematic sheet']]) {
        let result = overlay(drawings.base[kind], drawings.head[kind], title, review.revisions);
        if (kind === 'schematic' && review.same_schematic_inputs) {
            const raw = result;
            result = overlay(drawings.base[kind], drawings.base[kind], title, review.revisions, true);
            result.counts.identical_source_inputs = true;
            result.counts.rendered = raw.counts;
            // Preserve the actual frames' differences even for known-identical inputs.
            await writeFile(path.join(bundle, 'schematic-render-diff.svg'), raw.svg);
        }
        await writeFile(path.join(bundle, kind + '-diff.svg'), result.svg);
        overlays[kind] = result.counts;
    }
    const result = {revisions:review.revisions, views:results, overlays};
    await writeFile(path.join(bundle, 'viewer-verification.json'), JSON.stringify(result, null, 2) + '\n');
    console.log(JSON.stringify(results));
} finally { ws.close(); }
