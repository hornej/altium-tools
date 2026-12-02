// Decode Backplane v0.16.5 plot primitives in their shared micrometre coordinate system.
function primitives(frame) {
    const result = new Map();
    for (const chunk of frame.cs) {
        if (typeof chunk !== 'object' || !(chunk.d instanceof Uint8Array)) throw new Error('Expected a fresh geometry frame');
        let offset = 0, x = 0, y = 0;
        function uint() {
            let n = 0;
            for (let shift = 0; shift <= 28 && offset < chunk.d.length; shift += 7) {
                const byte = chunk.d[offset++];
                n += (byte & 127) * 2 ** shift;
                if (byte < 128) return n >>> 0;
            }
            throw new Error('Invalid plot coordinate');
        }
        function delta() {
            const n = uint();
            return (n >>> 1) ^ -(n & 1);
        }
        while (offset < chunk.d.length) {
            uint(); // index into the chunk's cross-probe text table
            const count = chunk.m === 2 ? 1 : uint();
            const points = [];
            if (count > (chunk.d.length - offset) / 2) throw new Error('Truncated plot primitive');
            for (let i = 0; i < count; i++) {
                x = (x + delta()) | 0;
                y = (y + delta()) | 0;
                points.push(x + ',' + y);
            }
            let svg;
            if (chunk.m === 0) svg = '<polygon fill="currentColor" points="' + points.join(' ') + '"/>';
            else if (chunk.m === 1) svg = '<polyline fill="none" stroke="currentColor" stroke-width="' +
                Math.max(1, chunk.w) + '" points="' + points.join(' ') + '"/>';
            else if (chunk.m === 2 && count === 1) svg = '<circle fill="currentColor" cx="' + x +
                '" cy="' + y + '" r="' + (chunk.w / 2) + '"/>';
            else throw new Error('Unsupported Backplane primitive mode ' + chunk.m);
            const key = [chunk.l, chunk.c, chunk.a, chunk.m, chunk.w, svg].join('|');
            const entry = result.get(key);
            if (entry) entry.count++;
            else result.set(key, {svg, count:1});
        }
    }
    return result;
}

export function overlay(baseFrame, headFrame, title, revisions, sameInputs = false) {
    const base = primitives(baseFrame), head = primitives(headFrame);
    const shared = [], removed = [], added = [];
    for (const [key, old] of base) {
        const now = head.get(key);
        const same = Math.min(old.count, now?.count ?? 0);
        for (let i = 0; i < same; i++) shared.push(old.svg);
        for (let i = same; i < old.count; i++) removed.push(old.svg);
        if (now) now.count -= same;
    }
    for (const item of head.values()) {
        for (let i = 0; i < item.count; i++) added.push(item.svg);
    }
    const a = baseFrame.box, b = headFrame.box;
    const x = Math.min(a[0], b[0]), y = Math.min(a[1], b[1]);
    const w = Math.max(a[2], b[2]) - x, h = Math.max(a[3], b[3]) - y;
    const margin = Math.max(100, 0.025 * Math.max(w,h));
    const viewBox = [x-margin,y-margin,w+2*margin,h+2*margin].join(' ');
    const counts = {shared:shared.length, removed:removed.length, added:added.length};
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 850" role="img">' +
        '<title>' + title + ' revision comparison</title><rect width="1200" height="850" fill="white"/>' +
        '<g font-family="Arial,sans-serif"><text x="24" y="33" font-size="23">' + title + '</text>' +
        '<text x="24" y="57" font-size="15" fill="#ad421f">Removed · ' + revisions.base.slice(0,9) + ' · ' + counts.removed + '</text>' +
        '<text x="318" y="57" font-size="15" fill="#006795">Added · ' + revisions.head.slice(0,9) + ' · ' + counts.added + '</text>' +
        '<text x="600" y="57" font-size="15" fill="#596773">Shared drawing primitives · ' + counts.shared + '</text></g>' +
        '<svg x="12" y="74" width="1176" height="764" viewBox="' + viewBox + '" stroke-linejoin="round" stroke-linecap="round">' +
        '<g color="#8b959d" opacity=".54">' + shared.join('') + '</g><g color="#ad421f" opacity=".85">' +
        removed.join('') + '</g><g color="#006795" opacity=".82">' + added.join('') + '</g></svg>' +
        (sameInputs ? '<text x="24" y="841" font-family="Arial,sans-serif" font-size="14">The committed schematic inputs are identical.</text>' : '') +
        '</svg>\n';
    return {svg, counts};
}
