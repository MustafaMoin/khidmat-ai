/* Accessible, zero-dependency, CSP-safe SVG charts for Khidmat AI. */
(function () {
  "use strict";

  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function trendChart(trend) {
    if (!trend || !trend.length) {
      return '<p class="muted small">No trend records yet.</p>';
    }
    const W = 560, H = 210, padL = 34, padR = 16, padT = 18, padB = 30;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxVal = Math.max(2, ...trend.map((d) => Math.max(d.requests || 0, d.deliveries || 0)));
    const groupW = plotW / trend.length;
    const barW = Math.min(20, groupW * 0.34);

    let grid = "";
    for (let i = 0; i <= 4; i++) {
      const y = padT + plotH - (plotH * i) / 4;
      const val = Math.round((maxVal * i) / 4);
      grid += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#E6EBE4" stroke-width="1"/>`;
      grid += `<text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#6B7F77" font-size="11">${val}</text>`;
    }

    let bars = "";
    trend.forEach((d, idx) => {
      const cx = padL + idx * groupW + groupW / 2;
      const reqH = ((d.requests || 0) / maxVal) * plotH;
      const delH = ((d.deliveries || 0) / maxVal) * plotH;
      bars += `<g>
        <title>${esc(d.date)}: ${d.requests} requests, ${d.deliveries} deliveries</title>
        <rect x="${(cx - barW - 2).toFixed(1)}" y="${(padT + plotH - reqH).toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(reqH, d.requests ? 3 : 0).toFixed(1)}" rx="3" fill="#0F3D30"/>
        <rect x="${(cx + 2).toFixed(1)}" y="${(padT + plotH - delH).toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(delH, d.deliveries ? 3 : 0).toFixed(1)}" rx="3" fill="#B88B3B"/>
        <text x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="#556B63" font-size="11">${esc(d.label)}</text>
      </g>`;
    });

    return `
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="7-day requests and completed deliveries chart">
        ${grid}${bars}
      </svg>
      <div class="chart-legend">
        <span><svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><rect width="10" height="10" rx="2" fill="#0F3D30"/></svg> Requests created</span>
        <span><svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><rect width="10" height="10" rx="2" fill="#B88B3B"/></svg> Deliveries completed</span>
      </div>`;
  }

  function pipelineChart(pipeline) {
    const entries = [
      { key: "Pending", label: "Pending / Needs Info", color: "#D97706" },
      { key: "Approved", label: "Approved / Partial", color: "#2563EB" },
      { key: "Assigned", label: "Assigned / Picked Up", color: "#1D6B54" },
      { key: "In Transit", label: "In Transit", color: "#0F766E" },
      { key: "Delivered", label: "Delivered", color: "#14532D" },
      { key: "Exception", label: "Exception / Failed", color: "#B91C1C" },
    ];
    const total = Math.max(1, entries.reduce((acc, e) => acc + (pipeline[e.key] || 0), 0));
    const W = 520, rowH = 31, H = entries.length * rowH + 8;

    const rows = entries
      .map((e, idx) => {
        const val = pipeline[e.key] || 0;
        const pct = Math.min(100, (val / total) * 100);
        const y = idx * rowH + 6;
        const trackW = 285;
        const fillW = Math.max(val ? 5 : 0, (pct / 100) * trackW);
        return `<g>
          <text x="0" y="${y + 15}" fill="#2F463F" font-size="12.5" font-weight="600">${esc(e.label)}</text>
          <rect x="165" y="${y + 4}" width="${trackW}" height="14" rx="7" fill="#ECE9DF"/>
          <rect x="165" y="${y + 4}" width="${fillW.toFixed(1)}" height="14" rx="7" fill="${e.color}"/>
          <text x="462" y="${y + 15}" fill="#142822" font-size="12.5" font-weight="700">${val} (${Math.round((val / total) * 100)}%)</text>
        </g>`;
      })
      .join("");

    return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Request fulfillment pipeline">${rows}</svg>`;
  }

  function categoryChart(byCategory) {
    const labels = {
      cooked_meals: "Cooked Meals",
      dry_ration: "Dry Ration",
      water_beverages: "Water",
      baby_nutrition: "Baby Nutrition",
      hygiene_supplies: "Hygiene Kits",
      medical_essentials: "Medical",
    };
    const keys = Object.keys(byCategory || {});
    if (!keys.length) return '<p class="muted small">No category data yet.</p>';
    const maxStock = Math.max(10, ...keys.map((k) => byCategory[k].available_stock || 0));
    const W = 520, rowH = 34, H = keys.length * rowH + 10;

    const rows = keys
      .map((k, idx) => {
        const item = byCategory[k];
        const y = idx * rowH + 8;
        const stockW = Math.max(item.available_stock ? 6 : 0, ((item.available_stock || 0) / maxStock) * 240);
        return `<g>
          <title>${esc(labels[k] || k)}: ${item.available_stock} units available, ${item.requests} requests</title>
          <text x="0" y="${y + 15}" fill="#2F463F" font-size="12.5" font-weight="600">${esc(labels[k] || k)}</text>
          <rect x="125" y="${y + 4}" width="240" height="14" rx="7" fill="#ECE9DF"/>
          <rect x="125" y="${y + 4}" width="${stockW.toFixed(1)}" height="14" rx="7" fill="#1D6B54"/>
          <text x="378" y="${y + 15}" fill="#142822" font-size="12" font-weight="600">${item.available_stock} units · ${item.requests} req</text>
        </g>`;
      })
      .join("");

    return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Available inventory by category">${rows}</svg>`;
  }

  function scoreRing(score) {
    const val = Math.max(0, Math.min(100, Number(score) || 0));
    const r = 34;
    const circ = 2 * Math.PI * r;
    const offset = circ * (1 - val / 100);
    const stroke = val >= 75 ? "#0F3D30" : val >= 55 ? "#B88B3B" : "#B91C1C";
    return `
      <div class="score-ring" aria-label="Allocation score ${val} out of 100">
        <svg viewBox="0 0 84 84">
          <circle cx="42" cy="42" r="${r}" fill="none" stroke="#E6EBE4" stroke-width="7"/>
          <circle cx="42" cy="42" r="${r}" fill="none" stroke="${stroke}" stroke-width="7" stroke-linecap="round"
                  stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${offset.toFixed(2)}"/>
        </svg>
        <span class="score-ring-val">${Math.round(val)}</span>
      </div>`;
  }

  window.KhidmatCharts = { trendChart, pipelineChart, categoryChart, scoreRing };
})();
