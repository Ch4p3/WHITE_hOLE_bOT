// Ejecución local sin red y con un DOM mínimo.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const root = "..";
const html = fs.readFileSync(path.join(__dirname, root, "docs/panel/index.html"), "utf8");
const code = html.split("<script>")[1].split("</script>")[0].replace(/\nload\(\);\s*$/, "");
const elements = new Map();
function byId(id) {
  if (!elements.has(id)) {
    elements.set(id, { innerHTML: "", style: {}, offsetWidth: 200,
      setAttribute(k, v) { this[k] = v; },
      addEventListener(k, v) { this[k] = v; },
      querySelector: byId, getBoundingClientRect() { return { left: 0, width: 960 }; }
    });
  }
  return elements.get(id);
}
const panel = { document: {getElementById: byId, querySelectorAll: () => []} };
vm.runInNewContext(code, panel);
const d = {youtube:[{estado:"public", vistas:11, titulo:"<ejemplo>"},{estado:"private", vistas:1024}],
  facebook: [{metricas:{fb_reels_total_plays:0,total_video_views:500}}, {metricas:{total_video_views:6}}],
  instagram: [{metricas:{views:0}}]};
const rows = panel.normalize(d);
assert.equal(rows.length, 4);
panel.kpis(d, rows);
assert.match(byId("kpis").innerHTML, />17</);
assert.equal(byId("warn").innerHTML, "");
panel.renderTop(rows);
assert.match(byId("top").innerHTML, /&lt;ejemplo&gt;/);
panel.kpis({...d, errores:["fb_videos"]}, rows);
assert.match(byId("kpis").innerHTML, />—</);
panel.kpis(d, rows.slice(0,3));
assert.match(byId("warn").innerHTML, /parcial/);
const serie = [10,11,null,0,12].map((n,i) => ({
  t: "2026-12-1" + i + " 05:00 UTC", yt_subs:n, ig_vistas: n == null ? null : n*100
}));
panel.renderHistory(serie);
assert.match(byId("hist").innerHTML, /Seguidores y suscriptores/);
assert.match(byId("hist").innerHTML, /<path d="M[\d.,]+L[\d.,]+M[\d.,]+L/);
byId("show-views").onclick();
assert.equal(byId("show-views")["aria-pressed"], "true");
assert.match(byId("hist").innerHTML, /Vistas de la muestra/);
assert.doesNotMatch(byId("hist").innerHTML, /NaN/);
byId("svg").mousemove({clientX:500});
assert.match(byId("#tip").innerHTML, /Instagram: <b>—/);
byId("show-followers").onclick();
assert.equal(byId("show-followers")["aria-pressed"], "true");
panel.renderHistory([]);
assert.match(byId("hist").innerHTML, /faltan mediciones/);
