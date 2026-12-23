/* Small SVG chart kit for the Leak Priority Desk. No library, works offline.
   - Colours are CSS custom properties (e.g. "--c1"), so every chart follows the light/dark theme.
   - Each chart returns an SVG string sized to the width it is given (crisp text, no scaling).
   - Tooltips: any element with data-tip shows it on hover / focus (see app.js). data-act makes it clickable.
   - Animation only on a chart's first draw (class "anim"); live refreshes never flicker. Reduced motion respected. */
"use strict";
const Charts = (() => {
  let uid = 0;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const v = (c) => (c && c.startsWith("--") ? `var(${c})` : c || "var(--c1)");
  const fmt = (n, d = 0) => (n === null || n === undefined || isNaN(n) ? "–" : Number(n).toLocaleString("en-GB", { maximumFractionDigits: d, minimumFractionDigits: 0 }));
  function niceMax(x) {
    if (!(x > 0)) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(x))), m = x / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  }
  function range(lo, hi, n = 4) {               // nice axis from lo..hi with ~n steps
    if (hi === lo) { hi = lo + 1; }
    const step = niceMax((hi - lo) / n);
    const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step;
    const t = []; for (let x = a; x <= b + step / 2; x += step) t.push(+x.toFixed(10));
    return { lo: a, hi: b, ticks: t };
  }
  const attrs = (o) => Object.entries(o).filter(([, x]) => x !== undefined && x !== null && x !== "").map(([k, x]) => `${k}="${E(x)}"`).join(" ");
  const open = (w, h, label, anim, cls = "") => `<svg class="chart ${anim ? "anim" : ""} ${cls}" viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="${E(label)}" preserveAspectRatio="none">`;
  const grad = (id, color, a = 0.42, b = 0.02, vertical = true) => `<linearGradient id="${id}" x1="0" y1="0" x2="${vertical ? 0 : 1}" y2="${vertical ? 1 : 0}"><stop offset="0" style="stop-color:${v(color)};stop-opacity:${a}"/><stop offset="1" style="stop-color:${v(color)};stop-opacity:${b}"/></linearGradient>`;
  const grad2 = (id, c1, c2) => `<linearGradient id="${id}" x1="0" y1="1" x2="0" y2="0"><stop offset="0" style="stop-color:${v(c1)}"/><stop offset="1" style="stop-color:${v(c2)}"/></linearGradient>`;

  /* ---------- line / area chart: several series over the same x labels ---------- */
  function area(o) {
    const id = ++uid, w = Math.max(240, o.w | 0), h = o.h || 220;
    const L = o.left ?? 44, R = o.right ?? 14, T = o.top ?? 14, B = o.bottom ?? 26;
    const n = o.labels.length, all = o.series.flatMap((s) => s.values.filter((x) => x !== null && x !== undefined));
    if (!n || !all.length) return `<div class="chart-empty">No data yet.</div>`;
    const yr = range(o.zero ? Math.min(0, ...all) : Math.min(...all), Math.max(...all), o.ticks || 4);
    const X = (i) => L + (n === 1 ? (w - L - R) / 2 : (i * (w - L - R)) / (n - 1));
    const Y = (y) => T + (h - T - B) * (1 - (y - yr.lo) / (yr.hi - yr.lo || 1));
    let s = open(w, h, o.label || "trend", o.anim) + "<defs>";
    o.series.forEach((se, k) => { s += grad(`ga${id}_${k}`, se.color, se.fillOpacity ?? 0.38); });
    s += `</defs>`;
    for (const t of yr.ticks) s += `<line class="grid" x1="${L}" x2="${w - R}" y1="${Y(t)}" y2="${Y(t)}"/><text class="tick" x="${L - 8}" y="${Y(t) + 4}" text-anchor="end">${E((o.yfmt || fmt)(t))}</text>`;
    if (o.band) {                                   // reference band, e.g. the 28-day normal
      const y1 = Y(Math.min(yr.hi, o.band.hi)), y2 = Y(Math.max(yr.lo, o.band.lo));
      s += `<rect class="band" x="${L}" y="${y1}" width="${w - L - R}" height="${Math.max(1, y2 - y1)}"/><text class="band-l" x="${w - R - 4}" y="${y1 - 4}" text-anchor="end">${E(o.band.label || "")}</text>`;
    }
    if (o.refLine !== undefined && o.refLine !== null) s += `<line class="ref" x1="${L}" x2="${w - R}" y1="${Y(o.refLine)}" y2="${Y(o.refLine)}"/><text class="band-l" x="${L + 4}" y="${Y(o.refLine) - 4}">${E(o.refLabel || "")}</text>`;
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((w - L - R) / 64))));
    o.labels.forEach((lab, i) => { if (i % every === 0 || i === n - 1) s += `<text class="tick" x="${X(i)}" y="${h - 7}" text-anchor="${i === 0 ? "start" : i === n - 1 ? "end" : "middle"}">${E(lab)}</text>`; });
    o.series.forEach((se, k) => {
      const pts = se.values.map((y, i) => (y === null || y === undefined ? null : [X(i), Y(y)])).filter(Boolean);
      if (!pts.length) return;
      const smooth = (p) => p.map((q, i) => { if (!i) return `M${q[0]},${q[1]}`; const a = p[i - 1], cx = (a[0] + q[0]) / 2; return `C${cx},${a[1]} ${cx},${q[1]} ${q[0]},${q[1]}`; }).join("");
      const d = o.straight ? pts.map((q, i) => `${i ? "L" : "M"}${q[0]},${q[1]}`).join("") : smooth(pts);
      if (se.fill !== false) s += `<path class="area" d="${d}L${pts[pts.length - 1][0]},${h - B}L${pts[0][0]},${h - B}Z" fill="url(#ga${id}_${k})"/>`;
      s += `<path class="line ${se.dash ? "dash" : ""}" pathLength="1" d="${d}" style="stroke:${v(se.color)}" />`;
    });
    // hover columns with a tooltip for every x
    const cw = (w - L - R) / Math.max(1, n - 1);
    for (let i = 0; i < n; i++) {
      const tip = (o.tipTitle ? o.tipTitle(i) : o.labels[i]) + "\n" + o.series.map((se) => `${se.name}: ${se.values[i] === null || se.values[i] === undefined ? "–" : (se.fmt || o.yfmt || fmt)(se.values[i])}`).join("\n");
      s += `<rect class="hov" x="${Math.max(L, X(i) - cw / 2)}" y="${T}" width="${Math.min(cw, w - R - Math.max(L, X(i) - cw / 2))}" height="${h - T - B}" data-tip="${E(tip)}" ${o.act ? `data-act="${E(o.act(i))}"` : ""}/>`;
    }
    if (o.highlightLast) {
      o.series.forEach((se) => { const i = se.values.length - 1, y = se.values[i]; if (y === null || y === undefined) return;
        s += `<circle class="pt-halo" cx="${X(i)}" cy="${Y(y)}" r="9" style="fill:${v(se.color)}"/><circle class="pt" cx="${X(i)}" cy="${Y(y)}" r="4.5" style="stroke:${v(se.color)}"/>`; });
    }
    return s + `</svg>`;
  }

  /* ---------- vertical bar chart (optionally stacked) ---------- */
  function bars(o) {
    const id = ++uid, w = Math.max(220, o.w | 0), h = o.h || 220;
    const n = o.data.length; if (!n) return `<div class="chart-empty">No data yet.</div>`;
    const labs = o.data.map((d) => String(d.short ?? d.label ?? "")), shown = labs.filter(Boolean);
    const gap = ((w - 42) / n) * (n / Math.max(1, shown.length));            // room between two printed labels
    const rotate = o.rotate ?? (Math.max(0, ...shown.map((x) => x.length)) * 6.6 > gap * 0.92);
    const L = o.left ?? 34, R = o.right ?? 8, T = o.top ?? 20, B = o.bottom ?? (rotate ? 58 : 28);
    const keys = o.keys || [{ key: "value", color: o.color || "--c1", name: o.name || "" }];
    const tot = (d) => keys.reduce((a, k) => a + (+(o.keys ? d.parts?.[k.key] : d.value) || 0), 0);
    const yr = range(0, Math.max(o.minMax || 0, ...o.data.map(tot)), o.ticks || 4);
    const Y = (y) => T + (h - T - B) * (1 - y / (yr.hi || 1));
    const slot = (w - L - R) / n, bw = Math.max(4, Math.min(o.maxBar || 38, slot * 0.62));
    let s = open(w, h, o.label || "bar chart", o.anim) + "<defs>";
    keys.forEach((k, j) => { s += grad2(`gb${id}_${j}`, k.color2 || k.color, k.color); });
    o.data.forEach((d, i) => { if (d.color) s += grad2(`gbi${id}_${i}`, d.color2 || d.color, d.color); });
    s += "</defs>";
    for (const t of yr.ticks) s += `<line class="grid" x1="${L}" x2="${w - R}" y1="${Y(t)}" y2="${Y(t)}"/><text class="tick" x="${L - 6}" y="${Y(t) + 4}" text-anchor="end">${E((o.yfmt || fmt)(t))}</text>`;
    o.data.forEach((d, i) => {
      const x = L + slot * i + (slot - bw) / 2;
      let base = 0;
      const parts = keys.map((k, j) => ({ k, j, val: +(o.keys ? d.parts?.[k.key] : d.value) || 0 })).filter((p) => p.val > 0);
      const tip = d.tip || `${d.label}\n` + keys.map((k) => `${k.name || o.name || "value"}: ${(o.vfmt || fmt)(+(o.keys ? d.parts?.[k.key] : d.value) || 0)}`).join("\n");
      s += `<g class="bar-g ${d.sel ? "sel" : ""}" style="--i:${i}" ${attrs({ "data-tip": tip, "data-act": d.act, tabindex: d.act ? 0 : undefined, role: d.act ? "button" : undefined, "aria-label": d.act ? tip.replace(/\n/g, ", ") : undefined })}>`;
      s += `<rect class="hit" x="${L + slot * i}" y="${T}" width="${slot}" height="${h - T - B}"/>`;
      parts.forEach((p, pi) => {
        const y0 = Y(base), y1 = Y(base + p.val), top = pi === parts.length - 1;
        const r = top ? Math.min(6, bw / 2) : 0, hh = Math.max(1, y0 - y1);
        const fill = d.color && !o.keys ? `url(#gbi${id}_${i})` : `url(#gb${id}_${p.j})`;
        s += r ? `<path class="bar" d="M${x},${y0}V${y1 + r}Q${x},${y1} ${x + r},${y1}H${x + bw - r}Q${x + bw},${y1} ${x + bw},${y1 + r}V${y0}Z" fill="${fill}"/>`
          : `<rect class="bar" x="${x}" y="${y1}" width="${bw}" height="${hh}" fill="${fill}"/>`;
        base += p.val;
      });
      if (o.valueLabels !== false && base > 0) s += `<text class="vlab" x="${x + bw / 2}" y="${Y(base) - 5}" text-anchor="middle">${E((o.vfmt || fmt)(base))}</text>`;
      const lx = x + bw / 2;
      s += rotate ? `<text class="tick" transform="translate(${lx + 3},${h - B + 13}) rotate(-35)" text-anchor="end">${E(d.short ?? d.label)}</text>`
        : `<text class="tick" x="${lx}" y="${h - 9}" text-anchor="middle">${E(d.short ?? d.label)}</text>`;
      s += `</g>`;
    });
    return s + "</svg>";
  }

  /* ---------- horizontal stacked bars (e.g. what makes up a score) ---------- */
  function hbars(o) {
    const w = Math.max(240, o.w | 0), rowH = o.rowH || 26, lw = o.labelW ?? Math.min(150, w * 0.34), T = 4;
    const h = T + rowH * o.data.length + 18;
    const keys = o.keys;
    const max = o.max || Math.max(1, ...o.data.map((d) => keys.reduce((a, k) => a + (+d.parts[k.key] || 0), 0)));
    const X = (x) => lw + (w - lw - 44) * (x / max);
    let s = open(w, h, o.label || "bars", o.anim);
    o.data.forEach((d, i) => {
      const y = T + i * rowH, bh = rowH - 10;
      let base = 0;
      const tip = d.tip || `${d.label}\n` + keys.map((k) => `${k.name}: ${fmt(+d.parts[k.key] || 0, 1)}`).join("\n");
      s += `<g class="bar-g ${d.sel ? "sel" : ""}" style="--i:${i}" ${attrs({ "data-tip": tip, "data-act": d.act, tabindex: d.act ? 0 : undefined, role: d.act ? "button" : undefined, "aria-label": d.act ? tip.replace(/\n/g, ", ") : undefined })}>`;
      s += `<rect class="hit" x="0" y="${y}" width="${w}" height="${rowH}"/><text class="hlab" x="${lw - 8}" y="${y + bh / 2 + 9}" text-anchor="end">${E(d.label)}</text>`;
      s += `<rect class="track" x="${lw}" y="${y + 5}" width="${w - lw - 44}" height="${bh}" rx="${bh / 2}"/>`;
      keys.forEach((k, j) => { const val = +d.parts[k.key] || 0; if (val <= 0) return;
        s += `<rect class="hbar" x="${X(base)}" y="${y + 5}" width="${Math.max(1.5, X(base + val) - X(base))}" height="${bh}" ${j === 0 ? `rx="${Math.min(4, bh / 2)}"` : ""} style="fill:${v(k.color)}"/>`; base += val; });
      s += `<text class="vlab" x="${X(base) + 6}" y="${y + bh / 2 + 9}">${E(d.value ?? fmt(base, 1))}</text></g>`;
    });
    return s + "</svg>";
  }

  /* ---------- donut with a total in the middle ---------- */
  function donut(o) {
    const size = o.size || 180, r = size / 2 - (o.thick || 18) / 2 - 4, c = size / 2, th = o.thick || 18;
    const total = o.data.reduce((a, d) => a + (d.value || 0), 0);
    let s = open(size, size, o.label || "donut", o.anim, "donut").replace('width="100%"', `width="${size}"`).replace('preserveAspectRatio="none"', "");
    s += `<circle class="donut-track" cx="${c}" cy="${c}" r="${r}" style="stroke-width:${th}"/>`;
    let acc = 0;
    const gap = o.data.filter((d) => d.value > 0).length > 1 ? 0.8 : 0;
    o.data.forEach((d) => {
      if (!(d.value > 0)) return;
      const len = (100 * d.value) / total;
      const tip = `${d.label}: ${fmt(d.value)} (${fmt(len, 0)}%)`;
      s += `<circle class="seg" pathLength="100" cx="${c}" cy="${c}" r="${r}" transform="rotate(-90 ${c} ${c})" style="stroke:${v(d.color)};stroke-width:${th};stroke-dasharray:${Math.max(0.1, len - gap)} ${100 - Math.max(0.1, len - gap)};stroke-dashoffset:${-acc}" ${attrs({ "data-tip": tip, "data-act": d.act, tabindex: d.act ? 0 : undefined, role: d.act ? "button" : undefined, "aria-label": d.act ? tip : undefined })}/>`;
      acc += len;
    });
    s += `<text class="donut-v" x="${c}" y="${c + 4}" text-anchor="middle">${E(o.center?.value ?? fmt(total))}</text><text class="donut-l" x="${c}" y="${c + 22}" text-anchor="middle">${E(o.center?.label ?? "Total")}</text>`;
    return s + "</svg>";
  }
  function legend(data, opts = {}) {
    const total = data.reduce((a, d) => a + (d.value || 0), 0);
    return `<ul class="legend ${opts.cls || ""}">${data.map((d) => `<li ${attrs({ "data-act": d.act, tabindex: d.act ? 0 : undefined, role: d.act ? "button" : undefined })}><i style="background:${v(d.color)}"></i><span>${E(d.label)}</span><b>${fmt(d.value)}</b>${opts.pct === false ? "" : `<em>${total ? fmt((100 * d.value) / total) : 0}%</em>`}</li>`).join("")}</ul>`;
  }

  /* ---------- half-circle gauge with an optional "normal" marker ---------- */
  function gauge(o) {
    const w = o.size || 200, h = w * 0.62 + 8, c = w / 2, cy = h - 18, r = w / 2 - 16, th = o.thick || 14;
    const f = (x) => Math.max(0, Math.min(1, (x - o.min) / ((o.max - o.min) || 1)));
    const pt = (t, rr = r) => [c - rr * Math.cos(Math.PI * t), cy - rr * Math.sin(Math.PI * t)];
    const arc = (t0, t1) => { const a = pt(t0), b = pt(t1); return `M${a[0]},${a[1]}A${r},${r} 0 0 1 ${b[0]},${b[1]}`; };      // a half circle never needs the large-arc flag
    const id = ++uid, val = f(o.value);
    let s = open(w, h, o.label || "gauge", o.anim, "gauge").replace('width="100%"', `width="${w}"`).replace('preserveAspectRatio="none"', "");
    s += `<defs><linearGradient id="gg${id}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" style="stop-color:${v(o.c1 || "--c2")}"/><stop offset="1" style="stop-color:${v(o.c2 || "--c1")}"/></linearGradient></defs>`;
    s += `<path class="gauge-track" d="${arc(0, 1)}" style="stroke-width:${th}"/>`;
    if (val > 0.001) s += `<path class="gauge-val" pathLength="1" d="${arc(0, Math.min(0.9999, val))}" stroke="url(#gg${id})" style="stroke-width:${th}"/>`;
    if (o.marker !== undefined && o.marker !== null) { const a = pt(f(o.marker), r + th / 2 + 3), b = pt(f(o.marker), r - th / 2 - 3);
      s += `<line class="gauge-mark" x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" data-tip="${E(o.markerLabel || "normal")}"/>`; }
    s += `<text class="gauge-v" x="${c}" y="${cy - 12}" text-anchor="middle">${E(o.text ?? fmt(o.value, 1))}</text><text class="gauge-l" x="${c}" y="${cy + 6}" text-anchor="middle">${E(o.sub || "")}</text>`;
    s += `<text class="tick" x="${16}" y="${cy + 14}" text-anchor="middle">${E(o.minLabel ?? fmt(o.min))}</text><text class="tick" x="${w - 16}" y="${cy + 14}" text-anchor="middle">${E(o.maxLabel ?? fmt(o.max))}</text>`;
    return s + "</svg>";
  }

  /* ---------- tiny sparkline ---------- */
  function spark(values, o = {}) {
    const w = o.w || 120, h = o.h || 32, vals = (values || []).filter((x) => x !== null && x !== undefined);
    if (vals.length < 2) return "";
    const lo = Math.min(...vals), hi = Math.max(...vals), sp = hi - lo || 1, id = ++uid;
    const pts = vals.map((y, i) => [2 + (i * (w - 4)) / (vals.length - 1), h - 3 - ((y - lo) / sp) * (h - 8)]);
    const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
    const last = pts[pts.length - 1];
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><defs>${grad(`gs${id}`, o.color || "--c1", 0.35, 0)}</defs><path d="${d}L${last[0]},${h}L2,${h}Z" fill="url(#gs${id})"/><path d="${d}" class="spark-line" style="stroke:${v(o.color || "--c1")}"/><circle cx="${last[0]}" cy="${last[1]}" r="2.6" style="fill:${v(o.color || "--c1")}"/></svg>`;
  }

  /* ---------- progress ring (0..100) ---------- */
  function ring(pct, o = {}) {
    const s = o.size || 44, th = o.thick || 5, r = s / 2 - th / 2 - 1, p = Math.max(0, Math.min(100, pct || 0));
    return `<svg class="ring" viewBox="0 0 ${s} ${s}" width="${s}" height="${s}" aria-hidden="true"><circle cx="${s / 2}" cy="${s / 2}" r="${r}" class="ring-track" style="stroke-width:${th}"/><circle cx="${s / 2}" cy="${s / 2}" r="${r}" pathLength="100" transform="rotate(-90 ${s / 2} ${s / 2})" class="ring-val" style="stroke:${v(o.color || "--c1")};stroke-width:${th};stroke-dasharray:${p} ${100 - p}"/>${o.text !== undefined ? `<text x="${s / 2}" y="${s / 2 + 4}" text-anchor="middle" class="ring-t">${E(o.text)}</text>` : ""}</svg>`;
  }

  return { area, bars, hbars, donut, legend, gauge, spark, ring, fmt, esc: E };
})();
