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
  drawDiagram();
  window.onhashchange = route; route();
})();

function showView(v) {
  $$("nav .tab").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  $("#view-diagram").classList.toggle("hidden", v !== "diagram");
  $("#view-books").classList.toggle("hidden", v !== "books");
  if (v === "books" && !S.topics.length) loadTopics();
}

function route() {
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

function renderConcept(c) {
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
  const el = $("#concept-panel");
  el.innerHTML = h; el.scrollTop = 0;
  $$("[data-cid]", el).forEach(a => a.onclick = () => selectConcept(+a.dataset.cid));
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
