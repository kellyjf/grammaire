// Browser for data/grammar.db: concept hierarchies (diagram) and book outlines (tree), served by src/gui/server.py.
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fold = s => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const api = p => fetch(p).then(r => { if (!r.ok) throw new Error(p + " " + r.status); return r.json(); });
const REL = { same: "traite", defines: "définit", narrower: "aspect", overlaps: "recoupe", broader: "plus large", mentions: "index" };
const TREE_NAMES = {};

const S = { meta: null, concepts: [], byId: {}, children: {}, open: new Set(), trees: new Set(["pos", "function"]), sel: null,
            topics: [], tById: {}, tKids: {}, tOpen: new Set(), tSel: null, mode: "text", page: null };

// ------------------------------------------------------------------ boot
(async function init() {
  S.meta = await api("/api/meta");
  const c = S.meta.counts;
  $("#stats").textContent = `${c.concepts} notions · ${c.topics} sections · ${c.passages} passages · ${c.examples} exemples · ${c.rules} règles`;
  S.meta.trees.forEach(t => TREE_NAMES[t.slug] = t.name);
  S.concepts = await api("/api/concepts");
  for (const x of S.concepts) { S.byId[x.id] = x; (S.children[x.parent_id] ||= []).push(x); }
  for (const k in S.children) S.children[k].sort((a, b) => a.ord - b.ord);
  // open the first two levels
  S.concepts.filter(x => x.depth <= 1).forEach(x => S.open.add(x.id));
  $("#trees").innerHTML = S.meta.trees.map(t => `<span class="chip ${S.trees.has(t.slug) ? "on" : ""}" data-tree="${t.slug}" title="${esc(t.description)}">${esc(t.name)}</span>`).join("");
  $$("#trees .chip").forEach(ch => ch.onclick = () => { const k = ch.dataset.tree; S.trees.has(k) ? S.trees.delete(k) : S.trees.add(k); ch.classList.toggle("on"); drawDiagram(); });
  $("#expand-all").onclick = () => { S.concepts.forEach(x => S.open.add(x.id)); drawDiagram(); };
  $("#collapse-all").onclick = () => { S.open = new Set(S.concepts.filter(x => x.depth < 1).map(x => x.id)); drawDiagram(); };
  $("#show-en").onchange = drawDiagram;
  $$("nav .tab").forEach(b => b.onclick = () => showView(b.dataset.view));
  // books
  for (const s of S.meta.sources) $("#f-source").insertAdjacentHTML("beforeend", `<option value="${s.id}">${esc(s.short_title)}</option>`);
  for (const x of S.concepts.filter(x => x.parent_id).sort((a, b) => a.name.localeCompare(b.name, "fr")))
    $("#f-concept").insertAdjacentHTML("beforeend", `<option value="${x.id}">${esc(x.name)}</option>`);
  ["#f-source", "#f-concept", "#f-linked"].forEach(s => $(s).onchange = drawTree);
  let tm; $("#f-text").oninput = () => { clearTimeout(tm); tm = setTimeout(drawTree, 150); };
  setupSearch();
  setupPhrase();
  drawDiagram();
  window.onhashchange = route; route();
})();

function showView(v) {
  $$("nav .tab").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  $("#view-diagram").classList.toggle("hidden", v !== "diagram");
  $("#view-books").classList.toggle("hidden", v !== "books");
  $("#view-phrase").classList.toggle("hidden", v !== "phrase");
  if (v === "books" && !S.topics.length) loadTopics();
}

function route() {
  const ph = location.hash.match(/^#phrase\/(.+)$/);
  if (ph) { showView("phrase"); $("#p-text").value = decodeURIComponent(ph[1]); analyzeSentence(false); return; }
  const m = location.hash.match(/^#(concept|topic)\/(\d+)/);
  if (!m) return;
  if (m[1] === "concept") { showView("diagram"); selectConcept(+m[2], false); }
  else { showView("books"); openTopic(+m[2], false); }
}

// ------------------------------------------------------------------ diagram (collapsible tidy tree, drawn as SVG)
function drawDiagram() {
  const en = $("#show-en").checked;
  const roots = S.meta.trees.filter(t => S.trees.has(t.slug)).map(t => S.concepts.find(c => c.slug === t.slug));
  const DX = 210, DY = 26, W = 186, H = 20;
  const nodes = [], links = [];
  let row = 0;
  function layout(c, depth) {
    const kids = S.open.has(c.id) ? (S.children[c.id] || []) : [];
    const n = { c, depth, kids: [] };
    if (!kids.length) { n.y = row++ * DY; }
    else {
      n.kids = kids.map(k => layout(k, depth + 1));
      n.y = (n.kids[0].y + n.kids[n.kids.length - 1].y) / 2;
    }
    nodes.push(n);
    n.kids.forEach(k => links.push([n, k]));
    return n;
  }
  roots.forEach(r => { layout(r, 0); row += 0.6; });
  const maxDepth = Math.max(0, ...nodes.map(n => n.depth));
  const width = (maxDepth + 1) * DX + 40, height = row * DY + 30;
  const label = c => { let t = en && c.name_en ? c.name_en : c.name; return t.length > 27 ? t.slice(0, 26) + "…" : t; };
  let svg = `<svg width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg"><g transform="translate(10,18)">`;
  for (const [a, b] of links) {
    const x1 = a.depth * DX + W, y1 = a.y, x2 = b.depth * DX, y2 = b.y, mx = (x1 + x2) / 2;
    svg += `<path class="link" d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}"/>`;
  }
  for (const n of nodes) {
    const c = n.c, x = n.depth * DX, y = n.y - H / 2, has = (S.children[c.id] || []).length;
    const cls = `node tree-${c.tree} ${c.depth === 0 ? "root" : ""} ${S.sel === c.id ? "sel" : ""}`;
    svg += `<g class="${cls}" data-id="${c.id}"><title>${esc(c.name)}${c.name_en ? " — " + esc(c.name_en) : ""}${c.nbooks ? ` · traité dans ${c.nbooks} livre(s)` : ""}</title>
      <rect x="${x}" y="${y}" width="${W}" height="${H}"/>
      <text x="${x + 8}" y="${n.y + 1}">${esc(label(c))}</text>
      ${c.nbooks ? `<text class="count" x="${x + W - (has ? 22 : 8)}" y="${n.y + 1}" text-anchor="end">${c.nbooks}</text>` : ""}
      ${has ? `<text class="tog" data-tog="${c.id}" x="${x + W - 8}" y="${n.y + 1}" text-anchor="end">${S.open.has(c.id) ? "−" : "+"}</text>` : ""}</g>`;
  }
  svg += "</g></svg>";
  $("#diagram").innerHTML = svg;
  $$("#diagram .node").forEach(g => g.onclick = ev => {
    const id = +g.dataset.id;
    if (ev.target.dataset.tog) { S.open.has(id) ? S.open.delete(id) : S.open.add(id); drawDiagram(); return; }
    if ((S.children[id] || []).length && !S.open.has(id)) S.open.add(id);
    selectConcept(id);
  });
}

async function selectConcept(id, push = true) {
  S.sel = id;
  // make sure the concept is visible
  let p = S.byId[id];
  while (p && p.parent_id) { S.open.add(p.parent_id); p = S.byId[p.parent_id]; }
  if (p && !S.trees.has(p.slug)) { S.trees.add(p.slug); $(`#trees .chip[data-tree=${p.slug}]`)?.classList.add("on"); }
  drawDiagram();
  $(`#diagram .node[data-id="${id}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (push) history.replaceState(null, "", "#concept/" + id);
  const c = await api("/api/concept/" + id);
  renderConcept(c);
}

function exampleHtml(e) {
  let t = e.text, out = "", pos = 0;
  for (const s of e.spans || []) { out += esc(t.slice(pos, s.start_char)) + "<mark>" + esc(t.slice(s.start_char, s.end_char)) + "</mark>"; pos = s.end_char; }
  out += esc(t.slice(pos));
  return out;
}

function locHtml(r) {
  const pg = r.printed_page ? `p. ${r.printed_page}` : `PDF p. ${r.pdf_page}`;
  return `<span class="loc">${pg}</span>`;
}

function pill(x) { return `<span class="pill ${x.tree || ""}" data-cid="${x.id}">${esc(x.name)}</span>`; }

function renderConcept(c, el = $("#concept-panel")) {
  const anc = []; let p = c.parent_id ? S.byId[c.parent_id] : null;
  while (p) { anc.unshift(p); p = p.parent_id ? S.byId[p.parent_id] : null; }
  const curated = c.definitions.filter(d => d.origin === "curated");
  const books = c.definitions.filter(d => d.origin !== "curated");
  const exCur = c.examples.filter(e => e.origin === "curated"), exBook = c.examples.filter(e => e.origin !== "curated");
  const labels = {};
  c.labels.filter(l => l.label_type !== "preferred").forEach(l => (labels[l.source || "termes"] ||= new Set()).add(l.label));
  const refsBy = {};
  c.references.forEach(r => (refsBy[r.source] ||= []).push(r));
  let h = `<div class="crumbs">${anc.map(a => `<a data-cid="${a.id}">${esc(a.name)}</a>`).join(" › ")}</div>
    <h2>${esc(c.name)} <span class="en">${esc(c.name_en || "")}</span></h2>
    ${curated.map(d => `<p class="def">${esc(d.text)}</p>`).join("")}`;
  if (c.children.length) h += `<h3>Sous-notions</h3>${c.children.map(x => pill({ ...x, tree: c.tree })).join("")}`;
  if (c.realized_by.length) h += `<h3>Peut être rempli par (nature)</h3>${c.realized_by.map(pill).join("")}`;
  if (c.realizes.length) h += `<h3>Fonctions possibles</h3>${c.realizes.map(x => pill({ ...x, tree: "function" })).join("")}`;
  if (c.related.length) h += `<h3>Voir aussi</h3>${c.related.map(x => pill(x)).join("")}`;
  if (exCur.length) h += `<h3>Exemples</h3>${exCur.map(e => `<div class="ex">${exampleHtml(e)}</div>`).join("")}`;
  if (books.length) h += `<h3>Définitions des livres</h3>${books.map(d => `<div class="def book"><span class="src">${esc(d.source)}</span>${locHtml(d)}
      <a class="cl" data-topic="${d.topic_id}">${esc(d.topic_path || "")}</a><div>${esc(d.text)}</div></div>`).join("")}`;
  if (exBook.length) h += `<h3>Exemples cités par les livres</h3>${exBook.slice(0, 30).map(e => `<div class="ex">« ${esc(e.text)} » <span class="cit">${esc(e.citation || "")}</span>
      <span class="src">${esc(e.source)}</span><a class="cl loc" data-topic="${e.topic_id}">${e.printed_page ? "p. " + esc(e.printed_page) : "PDF p. " + e.pdf_page}</a></div>`).join("")}`;
  h += `<h3>Sections des livres</h3>`;
  if (!c.references.length) h += `<p class="muted small">Aucune section de livre n’a été alignée sur cette notion (voir la notion parente).</p>`;
  for (const [src, rs] of Object.entries(refsBy)) {
    h += `<div class="small"><b>${esc(src)}</b></div><table class="refs">${rs.slice(0, 60).map(r => `<tr data-topic="${r.topic_id}">
      <td class="rel">${REL[r.relation] || r.relation}</td><td>${esc(r.path)}</td><td class="rel">${r.printed_page ? "p. " + esc(r.printed_page) : "PDF " + r.pdf_page}</td></tr>`).join("")}</table>`;
    if (rs.length > 60) h += `<div class="muted small">… ${rs.length - 60} autres</div>`;
  }
  if (Object.keys(labels).length) h += `<h3>Termes</h3>${Object.entries(labels).map(([k, v]) => `<div class="labels"><b>${esc(k)}</b> : ${[...v].map(esc).join(" · ")}</div>`).join("")}`;
  if (c.rules.length) h += `<h3>Règles (extraites, à relire) — ${c.rules.length}</h3>${c.rules.slice(0, 40).map(r => `<div class="rule" data-topic="${r.topic_id}">
      <span class="rt">${esc(r.rule_type)}</span>${esc(r.statement)} <span class="src">${esc(r.source)}</span>${locHtml(r)}</div>`).join("")}`;
  el.innerHTML = h; el.scrollTop = 0;
  const inPhrase = el.id === "phrase-panel";
  if (inPhrase) el.insertAdjacentHTML("afterbegin", `<div class="small"><a class="cl" data-cid-diagram="${c.id}">voir dans le diagramme des notions ↗</a></div>`);
  $$("[data-cid]", el).forEach(a => a.onclick = () => inPhrase ? phraseConcept(+a.dataset.cid) : selectConcept(+a.dataset.cid));
  $$("[data-cid-diagram]", el).forEach(a => a.onclick = () => { showView("diagram"); selectConcept(+a.dataset.cidDiagram); });
  $$("[data-topic]", el).forEach(a => a.onclick = () => { if (a.dataset.topic && a.dataset.topic !== "null") { showView("books"); openTopic(+a.dataset.topic); } });
}

// ------------------------------------------------------------------ book outlines
function loadTopics() {        // shared promise: the route and the tab switch may both ask at start-up
  return S.topicsLoading ||= (async () => {
  const topics = await api("/api/topics");
  S.tKids = {};
  for (const t of topics) {
    S.tById[t.id] = t;
    t.cids = t.concepts ? t.concepts.split(",").map(x => { const [id, rel] = x.split(":"); return { id: +id, rel }; }) : [];
    (S.tKids[t.parent_id ? "t" + t.parent_id : "s" + t.source_id] ||= []).push(t);
  }
  S.topics = topics;
  drawTree();
  })();
}

function drawTree() {
  if (!S.topics.length) return;
  const src = $("#f-source").value, txt = fold($("#f-text").value.trim()), cid = +$("#f-concept").value || null, linked = $("#f-linked").checked;
  // a topic is shown if it matches, or one of its descendants matches
  const descendants = new Set();
  if (cid) { const stack = [cid]; while (stack.length) { const x = stack.pop(); descendants.add(x); (S.children[x] || []).forEach(k => stack.push(k.id)); } }
  const match = t => (!txt || fold((t.number_label || "") + " " + t.title).includes(txt)) &&
                     (!cid || t.cids.some(c => descendants.has(c.id))) &&
                     (!linked || t.cids.some(c => c.rel !== "mentions"));
  const filtering = txt || cid || linked;
  const visible = new Set();
  if (filtering) {
    for (const t of S.topics) if (match(t)) { let p = t; while (p) { if (visible.has(p.id)) break; visible.add(p.id); p = p.parent_id ? S.tById[p.parent_id] : null; } }
  }
  const hl = s => { if (!txt) return esc(s); const f = fold(s), i = f.indexOf(txt); return i < 0 ? esc(s) : esc(s.slice(0, i)) + "<mark>" + esc(s.slice(i, i + txt.length)) + "</mark>" + esc(s.slice(i + txt.length)); };
  const dotColor = t => { const c = t.cids.find(c => c.rel !== "mentions"); return c ? `var(--${S.byId[c.id]?.tree || "muted"})` : "transparent"; };
  function branch(key, depth) {
    const kids = (S.tKids[key] || []).filter(t => !filtering || visible.has(t.id));
    if (!kids.length) return "";
    return "<ul>" + kids.map(t => {
      const has = (S.tKids["t" + t.id] || []).some(k => !filtering || visible.has(k.id));
      const open = filtering ? true : S.tOpen.has(t.id);
      return `<li><div class="row ${S.tSel === t.id ? "sel" : ""}" data-tid="${t.id}">
        <span class="tw" data-tw="${t.id}">${has ? (open ? "▾" : "▸") : ""}</span>
        <span class="dot" style="background:${dotColor(t)}"></span>
        ${t.number_label ? `<span class="num">${esc(t.number_label)}</span>` : ""}<span>${hl(t.title)}</span>
        <span class="pg">${t.printed_page ? "p. " + esc(t.printed_page) : "PDF " + t.pdf_page}</span></div>
        ${has && open ? branch("t" + t.id, depth + 1) : ""}</li>`;
    }).join("") + "</ul>";
  }
  let h = "<ul>";
  for (const s of S.meta.sources) {
    if (src && +src !== s.id) continue;
    const inner = branch("s" + s.id, 0);
    if (filtering && !inner) continue;
    const open = filtering || S.tOpen.has("s" + s.id) || src;
    h += `<li class="book"><div class="row" data-src="${s.id}"><span class="tw">${open ? "▾" : "▸"}</span><span>${esc(s.short_title)}</span>
          <span class="pg">${s.pdf_pages} p.</span></div>${open ? inner : ""}</li>`;
  }
  h += "</ul>";
  $("#tree").innerHTML = h;
  $$("#tree .row[data-src]").forEach(r => r.onclick = () => { const k = "s" + r.dataset.src; S.tOpen.has(k) ? S.tOpen.delete(k) : S.tOpen.add(k); drawTree(); });
  $$("#tree .row[data-tid]").forEach(r => r.onclick = ev => {
    const id = +r.dataset.tid;
    if (ev.target.dataset.tw) { S.tOpen.has(id) ? S.tOpen.delete(id) : S.tOpen.add(id); drawTree(); return; }
    S.tOpen.add(id); openTopic(id);
  });
}

async function openTopic(id, push = true) {
  if (!S.topics.length) await loadTopics();
  S.tSel = id;
  let t = S.tById[id];
  if (t) { S.tOpen.add("s" + t.source_id); let p = t; while (p && p.parent_id) { S.tOpen.add(p.parent_id); p = S.tById[p.parent_id]; } }
  drawTree();
  $(`#tree .row[data-tid="${id}"]`)?.scrollIntoView({ block: "nearest" });
  if (push) history.replaceState(null, "", "#topic/" + id);
  const d = await api("/api/topic/" + id);
  S.topic = d; S.page = 0;
  renderTopic();
}

function renderTopic() {
  const d = S.topic;
  const pdfLink = `/pdf/${d.code}.pdf#page=${d.pdf_page}`;
  let h = `<div class="crumbs"><span class="src">${esc(d.source)}</span> ${d.ancestors.map(a => `<a data-tid="${a.id}">${esc((a.number_label ? a.number_label + " " : "") + a.title)}</a>`).join(" › ")}</div>
    <h2>${d.number_label ? esc(d.number_label) + " " : ""}${esc(d.title)}</h2>
    <div class="small muted">${d.printed_page ? "page " + esc(d.printed_page) + " · " : ""}PDF page ${d.pdf_page}${d.pdf_half ? " (" + (d.pdf_half === "L" ? "gauche" : "droite") + ")" : ""}
      · position ${d.located === "heading" ? "au titre" : d.located === "link" ? "par signet" : "début de page"}
      ${d.concepts.length ? " · notions : " + d.concepts.map(c => `<span class="pill ${c.tree}" data-cid="${c.id}" title="${REL[c.relation] || c.relation}">${esc(c.name)}</span>`).join("") : ""}</div>
    <div class="subtabs"><button data-mode="text" class="${S.mode === "text" ? "active" : ""}">Texte (OCR)</button>
      <button data-mode="pdf" class="${S.mode === "pdf" ? "active" : ""}">Page du PDF</button>
      <a class="cl" href="${pdfLink}" target="_blank" rel="noopener">Ouvrir le PDF à cette page ↗</a></div>
    <div id="topic-body"></div>`;
  const el = $("#topic-panel");
  el.innerHTML = h; el.scrollTop = 0;
  $$(".subtabs button", el).forEach(b => b.onclick = () => { S.mode = b.dataset.mode; renderTopic(); });
  $$("[data-tid]", el).forEach(a => a.onclick = () => openTopic(+a.dataset.tid));
  $$("[data-cid]", el).forEach(a => a.onclick = () => { showView("diagram"); selectConcept(+a.dataset.cid); });
  S.mode === "pdf" ? renderPdf() : renderText();
}

function renderText() {
  const d = S.topic;
  let h = "", lastPage = null;
  if (d.children.length) h += `<div class="small">Sous-sections : ${d.children.map(c => `<a class="cl" data-tid="${c.id}">${esc((c.number_label ? c.number_label + " " : "") + c.title)}</a>`).join(" · ")}</div>`;
  for (const p of d.passages) {
    const key = p.pdf_page + (p.pdf_half || "");
    if (key !== lastPage) {
      h += `<div class="pagebreak" data-page="${p.pdf_page}" data-half="${p.pdf_half || ""}">${p.printed_page ? "page " + esc(p.printed_page) : ""} · PDF ${p.pdf_page}${p.pdf_half ? " " + p.pdf_half : ""} — voir la page</div>`;
      lastPage = key;
    }
    h += `<div class="passage ${p.kind}">${p.kind !== "explanation" && p.kind !== "heading" ? `<span class="kind">${esc(p.kind)}</span>` : ""}${esc(p.text)}</div>`;
  }
  if (!d.passages.length) h += `<p class="muted">Pas de texte pour cette section.</p>`;
  if (d.refs_out.length) h += `<h3>Renvois</h3>${d.refs_out.map(r => `<div class="small"><a class="cl" data-tid="${r.topic_id}">${esc(r.raw_text)}</a> → ${esc(r.title || "")} ${r.printed_page ? "p. " + esc(r.printed_page) : ""}</div>`).join("")}`;
  const el = $("#topic-body");
  el.innerHTML = h;
  $$("[data-tid]", el).forEach(a => a.onclick = () => a.dataset.tid !== "null" && openTopic(+a.dataset.tid));
  $$(".pagebreak", el).forEach(a => a.onclick = () => { S.mode = "pdf"; S.page = d.pages.findIndex(p => p.pdf_page === +a.dataset.page && (p.pdf_half || "") === a.dataset.half); if (S.page < 0) S.page = 0; renderTopic(); });
}

function renderPdf() {
  const d = S.topic, pages = d.pages.length ? d.pages : [{ pdf_page: d.pdf_page, pdf_half: d.pdf_half, printed_page: d.printed_page }];
  S.page = Math.max(0, Math.min(S.page, pages.length - 1));
  const p = pages[S.page];
  let hl = "";
  if (S.page === 0 && d.y != null) {
    const y1 = (d.end_pdf_page === p.pdf_page && d.end_y != null) ? d.end_y : 100000;
    hl = `&hl=${d.y},${y1}`;
  }
  const src = `/page/${d.code}/${p.pdf_page}.png?half=${p.pdf_half || ""}&dpi=140${hl}`;
  $("#topic-body").innerHTML = `<div class="pdfnav"><button id="pp" ${S.page === 0 ? "disabled" : ""}>◀</button>
      <span>${p.printed_page ? "page " + esc(p.printed_page) + " · " : ""}PDF ${p.pdf_page}${p.pdf_half ? " " + p.pdf_half : ""} (${S.page + 1}/${pages.length})</span>
      <button id="np" ${S.page >= pages.length - 1 ? "disabled" : ""}>▶</button>
      <a class="cl" href="/pdf/${d.code}.pdf#page=${p.pdf_page}" target="_blank" rel="noopener">ouvrir ↗</a></div>
    <div class="pdfview"><img src="${src}" alt="page ${p.pdf_page}"></div>`;
  $("#pp").onclick = () => { S.page--; renderPdf(); };
  $("#np").onclick = () => { S.page++; renderPdf(); };
}

// ------------------------------------------------------------------ search
function setupSearch() {
  const box = $("#results"); let tm;
  $("#q").oninput = () => {
    clearTimeout(tm);
    tm = setTimeout(async () => {
      const q = $("#q").value.trim();
      if (q.length < 2) { box.classList.add("hidden"); return; }
      const res = await api("/api/search?q=" + encodeURIComponent(q));
      box.innerHTML = res.length ? res.map(r => `<div data-kind="${r.kind}" data-id="${r.id}"><span class="k ${r.kind}">${{ concept: "notion", topic: "section", passage: "texte" }[r.kind]}</span>${esc(r.title).replace(/\[/g, "<b>").replace(/\]/g, "</b>")}<div class="sub">${esc(r.sub || "")}</div></div>`).join("")
                             : `<div class="muted">Aucun résultat</div>`;
      box.classList.remove("hidden");
      $$("div[data-kind]", box).forEach(d => d.onclick = () => {
        box.classList.add("hidden");
        if (d.dataset.kind === "concept") { showView("diagram"); selectConcept(+d.dataset.id); }
        else { showView("books"); openTopic(+d.dataset.id); }
      });
    }, 200);
  };
  document.addEventListener("click", e => { if (!e.target.closest(".search")) box.classList.add("hidden"); });
}

// ------------------------------------------------------------------ sentence analysis (spaCy, src/analyze.py)
const PHRASE_EXAMPLES = ["Le petit chat que Marie a adopté dort sur le canapé parce qu'il est fatigué.", "Je me demande si elle viendra demain.",
  "Les enfants ont été grondés par leur mère.", "Ne mange pas ces pommes vertes !", "Quand il pleut, nous restons à la maison et nous lisons des livres.",
  "Pierre trouve ce film ennuyeux.", "Il faut que tu finisses ton travail avant le dîner."];

function setupPhrase() {
  $("#p-examples").innerHTML = PHRASE_EXAMPLES.map((e, i) => `<span class="ex-s" data-i="${i}" title="${esc(e)}">${i + 1}</span>`).join("");
  $$("#p-examples .ex-s").forEach(x => x.onclick = () => { $("#p-text").value = PHRASE_EXAMPLES[+x.dataset.i]; analyzeSentence(); });
  $("#p-go").onclick = () => analyzeSentence();
  $("#p-text").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); analyzeSentence(); } };
}

async function analyzeSentence(push = true) {
  const text = $("#p-text").value.trim();
  if (!text) return;
  $("#p-diagram").innerHTML = `<p class="muted">Analyse…</p>`; $("#p-details").innerHTML = ""; $("#p-sentence").innerHTML = "";
  if (push) history.replaceState(null, "", "#phrase/" + encodeURIComponent(text));
  const a = await api("/api/analyze?q=" + encodeURIComponent(text));
  if (a.error) { $("#p-diagram").innerHTML = `<div class="error">${esc(a.error)}</div>`; return; }
  S.phrase = a; S.pSel = null;
  drawPhrase();
}

function phraseConcept(id) { api("/api/concept/" + id).then(c => renderConcept(c, $("#phrase-panel"))); }

const _ctx = document.createElement("canvas").getContext("2d");
function textW(t, px) { _ctx.font = `${px}px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`; return _ctx.measureText(t || "").width; }

function drawPhrase() {
  const a = S.phrase, toks = a.tokens;
  $("#p-sentence").innerHTML = a.sentence.map(n => `<span class="pill ${n.tree}" data-cid="${n.id}" title="${esc(n.why)}">${esc(n.name)}</span>`).join("")
    + `<span class="small muted"> · analyse automatique (${esc(a.model)}), à vérifier</span>`;
  const vshort = t => t.verb.map(v => v.name.toLowerCase()).filter(n => n !== "indicatif" || t.verb.length === 1).slice(-2).join(" · ");
  // columns
  let x = 10; const cx = [], cw = [];
  for (const t of toks) {
    const w = Math.max(textW(t.text, 17), textW(t.pos_fr, 11), textW(vshort(t), 10), 18) + 18;
    cx.push(x + w / 2); cw.push(w); x += w;
  }
  const width = x + 10;
  // arcs and their levels (an arc sits above every arc it contains)
  const arcs = toks.filter(t => t.head !== t.i && t.pos !== "PUNCT").map(t => ({ t, lo: Math.min(t.i, t.head), hi: Math.max(t.i, t.head) }));
  arcs.sort((p, q) => (p.hi - p.lo) - (q.hi - q.lo));
  for (const ar of arcs) ar.level = 1 + Math.max(0, ...arcs.filter(o => o !== ar && o.level && o.lo >= ar.lo && o.hi <= ar.hi).map(o => o.level));
  const maxLevel = Math.max(1, ...arcs.map(a => a.level)), LH = 24, base = 18 + maxLevel * LH;
  let svg = "";
  for (const ar of arcs) {
    const x1 = cx[ar.t.head], x2 = cx[ar.t.i], h = ar.level * LH, y = base - h, sg = Math.sign(x2 - x1);
    const xs = x1 + sg * 6;
    svg += `<path class="arc" d="M${xs},${base} L${xs},${y + 8} Q${xs},${y} ${xs + sg * 8},${y} L${x2 - sg * 8},${y} Q${x2},${y} ${x2},${y + 8} L${x2},${base - 2}"/>`;
    svg += `<path d="M${x2 - 4},${base - 8} L${x2},${base - 1} L${x2 + 4},${base - 8}" fill="#9aa3b2"/>`;
    const lw = textW(ar.t.label, 11) + 8, mx = (x1 + x2) / 2, n = ar.t.arc_notion;
    svg += `<rect class="arcbg" x="${mx - lw / 2}" y="${y - 7}" width="${lw}" height="14" rx="3"/>
      <text class="arcl ${n ? "" : "plain"}" x="${mx}" y="${y + 4}" text-anchor="middle" ${n ? `data-cid="${n.id}"` : ""}>
      <title>${esc(n ? n.name + " — " + n.why : ar.t.dep)}</title>${esc(ar.t.label)}</text>`;
  }
  for (const t of toks) {
    const n0 = t.nature[0];
    svg += `<text class="tok ${S.pSel === t.i ? "sel" : ""}" x="${cx[t.i]}" y="${base + 22}" text-anchor="middle" data-ti="${t.i}"><title>${esc(t.lemma)} · ${esc(t.pos)} ${esc(t.morph)}</title>${esc(t.text)}</text>`;
    if (t.pos_fr) svg += `<text class="posl" x="${cx[t.i]}" y="${base + 38}" text-anchor="middle" ${n0 ? `data-cid="${n0.id}"` : ""}><title>${esc(n0 ? n0.name : t.pos)}</title>${esc(t.pos_fr)}</text>`;
    if (t.verb.length) svg += `<text class="vcat" x="${cx[t.i]}" y="${base + 51}" text-anchor="middle" data-cid="${t.verb[t.verb.length - 1].id}"><title>${esc(t.verb.map(v => v.name).join(", "))}</title>${esc(vshort(t))}</text>`;
  }
  // brackets: propositions, then groups, packed into rows
  const rows = [];
  const spans = [...a.spans].sort((p, q) => (p.layer === q.layer ? 0 : p.layer === "proposition" ? -1 : 1) || (q.end - q.start) - (p.end - p.start));
  for (const sp of spans) {
    let r = rows.findIndex(row => row.every(o => sp.end < o.start || sp.start > o.end));
    if (r < 0) { rows.push([]); r = rows.length - 1; }
    rows[r].push(sp); sp.row = r;
  }
  const by = base + 66;
  for (const sp of spans) {
    const x1 = cx[sp.start] - cw[sp.start] / 2 + 4, x2 = cx[sp.end] + cw[sp.end] / 2 - 4, y = by + sp.row * 30;
    svg += `<path class="brk ${sp.layer}" d="M${x1},${y - 6} L${x1},${y} L${x2},${y} L${x2},${y - 6}"/>`;
    for (let i = sp.start; i < sp.end; i++)          // a gap where the span is interrupted (principale around a subordinate)
      if (sp.tokens && !sp.tokens.includes(i) && toks[i].pos !== "PUNCT") svg += `<line x1="${cx[i] - cw[i] / 2}" y1="${y}" x2="${cx[i] + cw[i] / 2}" y2="${y}" stroke="#fff" stroke-width="3"/>`;
    const name = sp.notion.name.replace(/^Subordonnée /, "sub. ").replace(/^Proposition /, "prop. ");
    svg += `<text class="brkl" x="${(x1 + x2) / 2}" y="${y + 13}" text-anchor="middle" data-cid="${sp.notion.id}"><title>${esc(sp.notion.name)} : « ${esc(sp.text)} » — ${esc(sp.notion.why)}</title>${esc(name)}</text>`;
  }
  const height = by + rows.length * 30 + 10;
  $("#p-diagram").innerHTML = `<svg width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">${svg}</svg>`;
  // the table of words
  const pills = lst => lst.map(n => `<span class="pill ${n.tree}" data-cid="${n.id}" title="${esc(n.why)}">${esc(n.name)}</span>`).join("");
  let h = `<table><tr><th>Mot</th><th>Nature</th><th>Verbe</th><th>Fonction</th><th class="why">spaCy</th></tr>`;
  for (const t of toks) {
    if (t.pos === "PUNCT") continue;
    h += `<tr data-ti="${t.i}" class="${S.pSel === t.i ? "sel" : ""}"><td><b>${esc(t.text)}</b> <span class="why">${esc(t.lemma !== t.text.toLowerCase() ? t.lemma : "")}</span></td>
      <td>${pills(t.nature)}</td><td>${pills(t.verb)}</td><td>${pills(t.function)}${t.function.length ? "" : `<span class="why">${esc(t.label)}</span>`}</td>
      <td class="why">${esc(t.pos)} · ${esc(t.dep)} → ${esc(toks[t.head].text)}</td></tr>`;
  }
  h += `</table>`;
  if (a.spans.length) h += `<h3>Groupes et propositions</h3>` + a.spans.map(sp => `<div class="small"><span class="pill ${sp.notion.tree}" data-cid="${sp.notion.id}">${esc(sp.notion.name)}</span> « ${esc(sp.text)} » <span class="why">${esc(sp.notion.why)}</span></div>`).join("");
  $("#p-details").innerHTML = h;
  const root = $("#view-phrase .pane.left");
  $$("[data-cid]", root).forEach(e => e.onclick = ev => { ev.stopPropagation(); phraseConcept(+e.dataset.cid); });
  $$("#p-diagram .tok, #p-details tr[data-ti]", root).forEach(e => e.onclick = () => {
    const t = toks[+e.dataset.ti]; S.pSel = t.i; drawPhrase();
    const n = t.function[0] || t.nature[0]; if (n) phraseConcept(n.id);
    $(`#p-details tr[data-ti="${t.i}"]`)?.scrollIntoView({ block: "nearest" });
  });
}
