import {
  GraphCanvas,
  icon,
  classIcon,
  color,
  escapeText as esc,
} from "./graph.js";
import { initializeBuilder, readBuilderPlan } from "./builder.js";
import { initializeDraft } from "./draft.js";
import { initializeDatabase } from "./database.js";
import { initializeQueryTrace, runTracedQuery } from "./trace.js";

const $ = (id) => document.getElementById(id);
const names = {
  classes: "Class",
  properties: "Relationship",
  entities: "Record",
  facts: "Fact",
};
const state = {
  graph: null,
  examples: [],
  example: null,
  mode: "definitions",
  selection: { kind: "classes", id: "work" },
  focus: "earthsea",
  queryMode: "example",
  running: false,
  status: null,
  editor: null,
};
const item = (kind, id) => state.graph?.[kind].find((entry) => entry.id === id);
const label = (kind, id) => item(kind, id)?.label || id;
const badge = (glyph, tint) =>
  '<span class="tile" style="background:' +
  tint +
  '">' +
  icon(glyph) +
  "</span>";
const choice = (value, caption) =>
  '<option value="' + esc(value) + '">' + esc(caption) + "</option>";
document.querySelectorAll("[data-icon]").forEach((el) => {
  el.innerHTML = icon(el.dataset.icon);
});
const canvas = new GraphCanvas($("graph"), choose);

async function api(url, payload, method = "POST") {
  const response = await fetch(
    url,
    payload === undefined
      ? {}
      : {
          method,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
  );
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("The app returned an unreadable response.");
  }
  if (!response.ok) {
    const problem = new Error(data.error || "The request failed.");
    problem.data = data;
    throw problem;
  }
  return data;
}
const database = initializeDatabase(api);
const queryTrace = initializeQueryTrace();

function page() {
  const titles = { explorer: "Library ontology", query: "Query lab", database: "Database" };
  const hash = location.hash.slice(1);
  const selected = Object.hasOwn(titles, hash) ? hash : "explorer";
  for (const id of Object.keys(titles)) {
    $(id).hidden = id !== selected;
    const link = $("nav-" + id);
    if (id === selected) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = titles[selected] + " · Forma";
  window.scrollTo(0, 0);
  if (selected === "explorer") canvas.draw();
  if (selected === "database") database.refresh();
}
window.addEventListener("hashchange", page);
page();
function graphCounts() {
  const g = state.graph;
  $("counts").innerHTML = ["classes", "properties", "entities"]
    .map(
      (k, i) =>
        "<span><b>" +
        g[k].length +
        "</b> " +
        ["classes", "relationships", "records"][i] +
        "</span>",
    )
    .join('<span class="meta-divider"></span>');
}
function updateCanvas() {
  const schema = state.mode === "definitions";
  $("definitions-toggle").setAttribute("aria-pressed", schema);
  $("records-toggle").setAttribute("aria-pressed", !schema);
  $("canvas-caption").textContent = schema
    ? "Schema view"
    : "Record neighborhood";
  $("legend-class").textContent = schema ? "Class" : "Record";
  $("legend-edge").textContent = schema ? "Relationship" : "Fact";
  $("map-help").textContent = schema
    ? "Select a class or relationship to inspect its definition."
    : "Choose a record to explore its neighbors, or a connection to inspect the fact.";
  $("record-picker-wrap").hidden = schema;
  $("record-picker").value = state.focus;
  canvas.set(state.graph, state.mode, state.selection, state.focus);
}
function choose(kind, id) {
  if (!item(kind, id)) return;
  const nextMode = ["classes", "properties"].includes(kind)
    ? "definitions"
    : "records";
  if (nextMode !== state.mode) canvas.fit();
  state.mode = nextMode;
  state.selection = { kind, id };
  if (kind === "entities") {
    if (state.focus !== id) canvas.fit();
    state.focus = id;
  }
  if (kind === "facts") {
    const fact = item(kind, id);
    if (![fact.source, fact.target].includes(state.focus)) {
      canvas.fit();
      state.focus = fact.source;
    }
  }
  updateCanvas();
  inspect();
}
function linkRow(kind, id, content, extra = "") {
  return (
    '<button class="inspect-row ' +
    extra +
    '" data-select-kind="' +
    kind +
    '" data-select-id="' +
    esc(id) +
    '">' +
    content +
    "</button>"
  );
}
function namedRow(kind, id) {
  return linkRow(
    kind,
    id,
    "<span>" +
      esc(label(kind, id)) +
      '</span><span class="arrow" aria-hidden="true">›</span>',
    "record-row",
  );
}
function group(heading, html, count) {
  return (
    '<div class="inspect-group"><div class="field-label">' +
    esc(heading) +
    (count === undefined
      ? ""
      : ' <span class="count-pill">' + count + "</span>") +
    "</div>" +
    html +
    "</div>"
  );
}
function relationshipRows(entry, collection, kind) {
  return collection
    .map((p) => {
      const outgoing = p.source === entry.id,
        other = outgoing ? p.target : p.source;
      const rel =
        kind === "properties" ? p.label : label("properties", p.property);
      const target =
        kind === "properties"
          ? label("classes", other)
          : label("entities", other);
      return linkRow(
        kind,
        p.id,
        '<span class="row-name">' +
          esc(rel) +
          '</span><span class="tail"><span class="arrow" title="' +
          (outgoing ? "Outgoing" : "Incoming") +
          '">' +
          (outgoing ? "→" : "←") +
          "</span>" +
          esc(target) +
          "</span>",
      );
    })
    .join("");
}
function inspect() {
  const { kind, id } = state.selection,
    entry = item(kind, id);
  if (!entry) return;
  const type = kind === "classes" ? id : entry.classId;
  const description = entry.description,
    heading =
      kind === "facts" ? label("properties", entry.property) : entry.label;
  let body =
    '<div class="identity">' +
    badge(type ? classIcon(type) : "route", type ? color(type) : "#f9dfc7") +
    '<div><div class="kind-label">' +
    names[kind] +
    "</div><h3>" +
    esc(heading) +
    "</h3></div></div>";
  if (description)
    body += '<p class="description">' + esc(description) + "</p>";
  if (kind === "classes") {
    const props = state.graph.properties.filter(
      (p) => p.source === id || p.target === id,
    );
    const records = state.graph.entities.filter((e) => e.classId === id);
    body += group(
      "Relationships",
      relationshipRows(entry, props, "properties") ||
        '<p class="no-content">Add a relationship to connect this class.</p>',
      props.length,
    );
    body += group(
      "Records",
      records
        .slice(0, 3)
        .map((e) => namedRow("entities", e.id))
        .join("") +
        (records.length > 3
          ? "<details><summary>Show " +
            (records.length - 3) +
            " more</summary>" +
            records
              .slice(3)
              .map((e) => namedRow("entities", e.id))
              .join("") +
            "</details>"
          : "") ||
        '<p class="no-content">Add a record to populate this class.</p>',
      records.length,
    );
  } else if (kind === "entities") {
    body += group("Class", namedRow("classes", entry.classId));
    const facts = state.graph.facts.filter(
      (p) => p.source === id || p.target === id,
    );
    body += group(
      "Connected facts",
      relationshipRows(entry, facts, "facts") ||
        '<p class="no-content">Add a fact to connect this record.</p>',
      facts.length,
    );
  } else if (kind === "properties") {
    body +=
      group("Source class", namedRow("classes", entry.source)) +
      group("Target class", namedRow("classes", entry.target));
    const facts = state.graph.facts.filter((e) => e.property === id);
    body += group(
      "Example facts",
      facts
        .slice(0, 3)
        .map((f) =>
          linkRow(
            "facts",
            f.id,
            "<span>" +
              esc(label("entities", f.source)) +
              " → " +
              esc(label("entities", f.target)) +
              "</span>",
          ),
        )
        .join("") ||
        '<p class="no-content">Add a fact using this relationship.</p>',
      facts.length,
    );
  } else {
    body +=
      group("Source record", namedRow("entities", entry.source)) +
      group("Relationship", namedRow("properties", entry.property)) +
      group("Target record", namedRow("entities", entry.target));
  }
  $("details").innerHTML = body;
}
$("details").addEventListener("click", (event) => {
  const row = event.target.closest("[data-select-id]");
  if (row) choose(row.dataset.selectKind, row.dataset.selectId);
});
function setGraph(graph) {
  state.graph = graph;
  graphCounts();
  $("record-picker").innerHTML = graph.classes
    .map(
      (c) =>
        '<optgroup label="' +
        esc(c.label) +
        '">' +
        graph.entities
          .filter((e) => e.classId === c.id)
          .map((e) => choice(e.id, e.label))
          .join("") +
        "</optgroup>",
    )
    .join("");
  initializeBuilder($("builder-box"), graph);
  updateCanvas();
  inspect();
}
$("record-picker").addEventListener("change", () =>
  choose("entities", $("record-picker").value),
);
$("definitions-toggle").onclick = () => {
  if (state.mode !== "definitions")
    choose("classes", item("entities", state.focus)?.classId || "work");
};
$("records-toggle").onclick = () => {
  if (!state.graph || state.mode === "records") return;
  const { kind, id } = state.selection;
  const record =
    kind === "classes"
      ? state.graph.entities.find((e) => e.classId === id)
      : null;
  const fact =
    kind === "properties"
      ? state.graph.facts.find((f) => f.property === id)
      : null;
  if (fact) choose("facts", fact.id);
  else if (record) choose("entities", record.id);
  else if (state.graph.entities.length) choose("entities", state.focus);
};
$("zoom-in").onclick = () => canvas.zoom(1.25);
$("zoom-out").onclick = () => canvas.zoom(0.8);
$("fit").onclick = () => canvas.fit();
function menu(open) {
  $("add-menu").hidden = !open;
  $("add-toggle").setAttribute("aria-expanded", open);
}
$("add-toggle").onclick = () => {
  if (state.graph) menu($("add-menu").hidden);
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".add-group")) menu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("add-menu").hidden) {
    menu(false);
    $("add-toggle").focus();
  }
});
$("add-menu").onclick = (e) => {
  const btn = e.target.closest("[data-add]");
  if (btn) {
    menu(false);
    openEditor(btn.dataset.add);
  }
};
const openDraft = initializeDraft({
  api,
  getGraph: () => state.graph,
  onApplied: ({ graph, classId }) => {
    setGraph(graph);
    canvas.fit();
    choose("classes", classId);
  },
});
$("open-draft").onclick = () => {
  menu(false);
  openDraft();
};
$("edit").onclick = () => openEditor(state.selection.kind, state.selection.id);
function field(key, caption, element) {
  return (
    '<div class="modal-field"><label for="field-' +
    key +
    '">' +
    esc(caption) +
    "</label>" +
    element +
    "</div>"
  );
}
function selectField(key, caption, entries, selected) {
  return field(
    key,
    caption,
    '<select required name="' +
      key +
      '" id="field-' +
      key +
      '">' +
      entries
        .map(
          (e) =>
            '<option value="' +
            esc(e.id) +
            '" ' +
            (e.id === selected ? "selected" : "") +
            ">" +
            esc(e.label) +
            "</option>",
        )
        .join("") +
      "</select>",
  );
}
function openEditor(kind, id) {
  if (!state.graph) return;
  const entry = item(kind, id) || {},
    g = state.graph;
  state.editor = { kind, id };
  $("form-title").textContent =
    (id ? "Edit " : "Add ") + names[kind].toLowerCase();
  $("form-error").textContent = "";
  let body = "";
  if (kind !== "facts")
    body += field(
      "label",
      "Name",
      '<input name="label" id="field-label" maxlength="160" required value="' +
        esc(entry.label || "") +
        '">',
    );
  if (["classes", "properties"].includes(kind))
    body += field(
      "description",
      "Definition",
      '<textarea name="description" id="field-description" maxlength="2000" rows="3">' +
        esc(entry.description || "") +
        "</textarea>",
    );
  if (kind === "properties")
    body +=
      selectField(
        "source",
        "Source class",
        g.classes,
        entry.source ||
          (state.selection.kind === "classes" ? state.selection.id : undefined),
      ) + selectField("target", "Target class", g.classes, entry.target);
  if (kind === "entities")
    body += selectField(
      "classId",
      "Class",
      g.classes,
      entry.classId ||
        (state.selection.kind === "classes" ? state.selection.id : undefined),
    );
  if (kind === "facts") {
    body +=
      selectField(
        "property",
        "Relationship",
        g.properties,
        entry.property ||
          (state.selection.kind === "properties"
            ? state.selection.id
            : undefined),
      ) + '<div id="fact-ends"></div>';
  }
  $("form-fields").innerHTML = body;
  if (kind === "facts") {
    const endpoints = () => {
      const prop = item("properties", $("field-property").value);
      const from = g.entities.filter((e) => e.classId === prop?.source),
        to = g.entities.filter((e) => e.classId === prop?.target);
      $("fact-ends").innerHTML =
        selectField(
          "source",
          "Source record · " + label("classes", prop?.source || ""),
          from,
          entry.source || state.focus,
        ) +
        selectField(
          "target",
          "Target record · " + label("classes", prop?.target || ""),
          to,
          entry.target || state.focus,
        );
      $("form-error").textContent =
        from.length && to.length
          ? ""
          : "Create a record of each required class before adding this fact.";
    };
    endpoints();
    $("field-property").onchange = endpoints;
  }
  $("editor").showModal();
  $("form-fields").querySelector("input,select,textarea")?.focus();
}
$("close-editor").onclick = $("cancel-edit").onclick = () =>
  $("editor").close();
$("editor-form").onsubmit = async (e) => {
  e.preventDefault();
  const { kind, id } = state.editor;
  const data = Object.fromEntries(new FormData(e.currentTarget)),
    previous = new Set(state.graph[kind].map((i) => i.id));
  $("save-edit").disabled = true;
  $("form-error").textContent = "";
  try {
    const graph = await api(
      "/api/" + kind + (id ? "/" + encodeURIComponent(id) : ""),
      data,
      id ? "PUT" : "POST",
    );
    const next =
      id ||
      graph[kind].find(
        (i) =>
          !previous.has(i.id) &&
          Object.entries(data).every(([k, v]) => i[k] === v.trim()),
      )?.id ||
      graph[kind].findLast((i) => !previous.has(i.id))?.id;
    setGraph(graph);
    if (next) choose(kind, next);
    $("editor").close();
    await loadExamples();
  } catch (error) {
    if ($("editor").open) $("form-error").textContent = error.message;
    else showLoadError(error);
  } finally {
    $("save-edit").disabled = false;
  }
};

function refreshExamples() {
  $("quick-example").innerHTML = state.examples
    .map((ex) => choice(ex.id, ex.question))
    .join("");
  $("quick-example").value = state.example || "";
  $("quick-run").disabled = state.running || !state.examples.length;
  $("examples").innerHTML =
    state.examples
      .map(
        (ex) =>
          '<button class="example-choice" data-example="' +
          esc(ex.id) +
          '" aria-pressed="' +
          (ex.id === state.example) +
          '">' +
          esc(ex.question) +
          "</button>",
      )
      .join("") ||
    '<p class="no-content">Build a path to query the current graph.</p>';
  runAvailability();
}
async function loadExamples() {
  const { examples } = await api("/api/examples");
  state.examples = examples;
  if (!examples.some((e) => e.id === state.example))
    state.example = examples[0]?.id;
  refreshExamples();
}
function runAvailability() {
  $("run-query").disabled =
    state.running ||
    !state.graph ||
    (state.queryMode === "example" && !state.example) ||
    (state.queryMode === "model" &&
      (!state.status?.ready || !$("question").value.trim()));
}
function queryMode(mode) {
  state.queryMode = mode;
  for (const key of ["model", "example", "builder"])
    $(key + "-mode").setAttribute("aria-pressed", key === mode);
  $("sample-box").hidden = mode !== "example";
  $("question-box").hidden = mode !== "model";
  $("builder-box").hidden = mode !== "builder";
  runAvailability();
}
for (const key of ["model", "example", "builder"])
  $(key + "-mode").onclick = () => queryMode(key);
$("question").oninput = runAvailability;
$("examples").onclick = (e) => {
  const ex = e.target.closest("[data-example]");
  if (ex) {
    state.example = ex.dataset.example;
    refreshExamples();
  }
};
$("quick-example").onchange = () => {
  state.example = $("quick-example").value;
  refreshExamples();
};
$("quick-run").onclick = () => {
  queryMode("example");
  location.hash = "query";
  runQuery();
};
$("run-query").onclick = runQuery;
const code = (value) => '<pre class="code-block">' + esc(value) + "</pre>";
function renderTrace(data) {
  if (!data) {
    $("trace").innerHTML =
      '<div class="trace-empty">' +
      badge("route", "#dce5ff") +
      "<h3>Ready to trace</h3><p>Run a query to see the relationships it follows, its SQL, and its results.</p></div>";
    return;
  }
  const { question, origin, path, rows, params, sql, plan } = data;
  const pathChip = (id) =>
    '<span class="path-token">' + esc(label("classes", id)) + "</span>";
  const chain = path
    .map((id, i) => {
      if (!i) return pathChip(id);
      const step = plan.steps[i - 1],
        rel = label("properties", step.property);
      return (
        '<span class="path-relation">' +
        (step.reverse ? "← " : "") +
        esc(rel) +
        (step.reverse ? "" : " →") +
        "</span>" +
        pathChip(id)
      );
    })
    .join("");
  const hasCount = rows.length && Object.hasOwn(rows[0], "count");
  const results = hasCount
    ? '<div class="results-count">' + esc(rows[0].count) + "</div>"
    : rows.length
      ? '<ul class="results-list">' +
        rows.map((row) => "<li>" + esc(row.label) + "</li>").join("") +
        "</ul>"
      : '<p class="no-content">No records matched this path and its filters.</p>';
  $("trace").innerHTML =
    '<div class="trace-section"><div class="trace-label">' +
    ({
      example: "Saved example",
      ollama: "Ollama plan",
      builder: "Path builder",
    }[origin] || "Query") +
    '</div><p class="trace-question">' +
    esc(question) +
    '</p></div><div class="trace-section"><h3>Graph path</h3><div class="path-steps">' +
    chain +
    '</div></div><div class="trace-section"><h3>' +
    (hasCount ? "Count" : "Results · " + rows.length) +
    "</h3>" +
    results +
    "</div><details><summary>Interpreted plan</summary>" +
    code(JSON.stringify(plan, null, 2)) +
    "</details><details><summary>Executed SQL and parameters</summary>" +
    code(sql) +
    '<div class="trace-label">Bound parameters</div>' +
    code(JSON.stringify(params)) +
    "</details>";
}
async function runQuery() {
  if (state.running) return;
  state.running = true;
  runAvailability();
  $("quick-run").disabled = true;
  queryTrace.start();
  $("run-status").textContent = state.queryMode === "model"
    ? "Ollama is interpreting your question…"
    : "Executing graph query…";
  $("trace").innerHTML =
    '<div class="trace-empty"><h3>Query in progress</h3></div>';
  try {
    let payload;
    if (state.queryMode === "example") payload = { example: state.example };
    else if (state.queryMode === "builder")
      payload = { plan: readBuilderPlan() };
    else payload = { question: $("question").value.trim() };
    renderTrace(await runTracedQuery(payload, queryTrace.append));
    queryTrace.finish();
    $("run-status").textContent = "Query complete.";
  } catch (error) {
    queryTrace.finish(error.message);
    $("run-status").textContent = "Query could not complete.";
    $("trace").innerHTML =
      '<div class="trace-error">' +
      esc(error.message) +
      "</div>" +
      (error.data?.plan
        ? "<details open><summary>Proposed plan</summary>" +
          code(JSON.stringify(error.data.plan, null, 2)) +
          "</details>"
        : "");
  } finally {
    state.running = false;
    refreshExamples();
  }
}
function showLoadError(error) {
  $("load-error").hidden = false;
  $("load-error").textContent = error.message;
}
async function status() {
  try {
    state.status = await api("/api/status");
  } catch {
    state.status = { ready: false, detail: "Ollama status is unavailable." };
  }
  const { ready, model, detail } = state.status;
  const waiting =
    detail === "Waiting for model download."
      ? "Waiting for model"
      : "Waiting for Ollama";
  $("status").classList.toggle("ready", !!ready);
  $("open-draft").disabled = !ready;
  $("draft-availability").hidden = !!ready;
  $("draft-availability").textContent = ready ? "" : waiting;
  $("status").querySelector("span").textContent = ready
    ? "Ollama · " + model
    : waiting;
  $("status").title = detail || model || "";
  $("model-help").textContent = ready
    ? "Your local " +
      model +
      " model proposes a graph path. Forma checks it before execution."
    : (detail || "Ollama is starting.") +
      " Saved examples and the path builder are available.";
  runAvailability();
}
renderTrace(null);
queryMode("example");
Promise.all([api("/api/graph").then(setGraph), loadExamples()]).catch(
  showLoadError,
);
async function pollStatus() {
  await status();
  setTimeout(pollStatus, state.status?.ready ? 30000 : 5000);
}
pollStatus();
