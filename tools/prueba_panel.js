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
vm.runInNewContext(`
  fecha48 = Date.parse("2026-12-15T00:00Z");
  ROWS = [1,2,3,4].map(id=>({net:"ig",id,title:"<prueba>",date:"2026-12-11T00:00Z"}));
  cortes={"ig:1":{v:100,a:5,min:2880},"ig:2":{v:200,a:1,min:2820},
          "ig:3":{v:1000,a:10,min:4320},"ig:4":{v:500,a:null,min:2900}};
  comparar("ig");
`,panel);
assert.match(byId("balance48").innerHTML, />200</);
assert.match(byId("balance48").innerHTML, />20</);
assert.match(byId("note48").textContent, /2 de 3/);
assert.match(byId("rows48").innerHTML, /&lt;prueba&gt;/);
byId("pick-fb").onclick();
assert.match(byId("note48").textContent, /Aún no/);
