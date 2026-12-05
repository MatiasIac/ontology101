const PAGE_SIZE = 25;

const descriptions = new Map([
  ["library_catalog", "One row per copy, combining book and branch information with sample inventory and lending data."],
  ["inventory", "Shelf location, condition, purchase date, and cost in USD for each inventoried copy."],
  ["loans", "Sample lending history. An empty return date means the loan is still open."],
  ["members", "Fictional library members and the dates they joined."],
  ["classes", "Each row defines a type of thing in the ontology."],
  ["properties", "Each row defines a relationship. The source and target reference class IDs."],
  ["entities", "Each row is a record. Its classId references a row in classes."],
  ["facts", "Each row connects two entity IDs using a relationship ID from properties."],
]);

const libraryTables = ["library_catalog", "inventory", "loans", "members"];
const ontologyTables = ["classes", "properties", "entities", "facts"];
const catalogColumns = new Map([
  ["title", "Book title"],
  ["loan_status", "Loan status"],
  ["acquisition_cost", "Cost (USD)"],
  ["shelf_location", "Shelf"],
  ["branch", "Branch"],
  ["author", "Author"],
  ["copy", "Copy"],
  ["edition", "Edition"],
  ["acquired_on", "Acquired on"],
  ["condition", "Condition"],
  ["copy_id", "Copy ID"],
]);
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

function catalogGroups(tables) {
  const remaining = new Map(tables.map((entry) => [entry.name, entry]));
  function take(names) {
    const entries = names.map((name) => remaining.get(name)).filter(Boolean);
    for (const entry of entries) remaining.delete(entry.name);
    return entries;
  }
  return [
    ["Library data", take(libraryTables)],
    ["Ontology", take(ontologyTables)],
    ["Other tables", [...remaining.values()]],
  ].filter(([, entries]) => entries.length > 0);
}

function tableLabel(name) {
  return name === "library_catalog" ? "Library catalog" : name;
}

function quantity(count, noun) {
  return count.toLocaleString() + " " + noun + (count === 1 ? "" : "s");
}

function cellValue(value) {
  if (value === null) return "NULL";
  if (value === "") return '""';
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

export function initializeDatabase(api) {
  const byId = (id) => document.getElementById("db-" + id);
  const tableList = byId("table-list");
  const picker = byId("picker");
  const grid = byId("grid");
  const message = byId("state");
  const footer = byId("footer");
  const prev = byId("prev");
  const next = byId("next");
  const table = grid.querySelector("table");
  let tables = [], selected = "", offset = 0, request = 0;

  function showMessage(text, isError = false) {
    message.hidden = !text;
    message.textContent = text;
    message.classList.toggle("db-error", isError);
  }

  function updateTableButtons() {
    picker.value = selected;
    for (const button of tableList.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.name === selected));
    }
  }

  function renderCatalog() {
    const sections = document.createDocumentFragment();
    const selectGroups = document.createDocumentFragment();
    for (const [heading, entries] of catalogGroups(tables)) {
      const section = document.createElement("section");
      const title = document.createElement("h3");
      title.textContent = heading;
      section.append(title);
      const group = document.createElement("optgroup");
      group.label = heading;
      for (const { name, rowCount } of entries) {
        const caption = tableLabel(name);
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.name = name;
        button.setAttribute("aria-label", caption + ", " + quantity(rowCount, "row"));
        const label = document.createElement("span");
        label.textContent = caption;
        const total = document.createElement("span");
        total.className = "db-row-count";
        total.textContent = rowCount.toLocaleString();
        button.append(label, total);
        section.append(button);
        group.append(new Option(caption + " · " + quantity(rowCount, "row"), name));
      }
      sections.append(section);
      selectGroups.append(group);
    }
    tableList.replaceChildren(sections);
    picker.replaceChildren(selectGroups);
    updateTableButtons();
  }

  function updateScrollHint() {
    byId("scroll-hint").hidden = grid.hidden || grid.clientWidth === 0 ||
      grid.scrollLeft + grid.clientWidth >= grid.scrollWidth - 2;
  }
  new ResizeObserver(updateScrollHint).observe(grid);
  grid.addEventListener("scroll", updateScrollHint, { passive: true });

  function renderPage(data) {
    const catalog = selected === "library_catalog";
    const costInUSD = catalog || selected === "inventory";
    let columns = data.columns;
    if (catalog) {
      const byName = new Map(columns.map((column) => [column.name, column]));
      columns = [...catalogColumns.keys()].map((name) => byName.get(name)).filter(Boolean)
        .concat(columns.filter((column) => !catalogColumns.has(column.name)));
    }
    const heads = document.createElement("tr");
    for (const column of columns) {
      const th = document.createElement("th");
      th.scope = "col";
      const type = document.createElement("small");
      type.textContent = catalog ? column.name :
        [column.type, column.primaryKey ? "Primary key" : ""].filter(Boolean).join(" · ");
      const caption = catalog ? (catalogColumns.get(column.name) || column.name) :
        column.name + (costInUSD && column.name === "acquisition_cost" ? " (USD)" : "");
      th.append(caption, type);
      heads.append(th);
    }
    table.tHead.replaceChildren(heads);
    table.classList.toggle("db-catalog", catalog);
    const rows = data.rows.map((row, index) => {
      const tr = document.createElement("tr");
      for (const column of columns) {
        const td = document.createElement("td");
        const value = row[column.name];
        const linked = data.linkedLabels?.[index]?.[column.name];
        if (typeof linked === "string" && linked && linked !== String(value)) {
          const key = document.createElement("code");
          key.textContent = cellValue(value);
          td.append(linked, key);
          td.classList.add("db-prose", "db-linked");
        } else if (costInUSD && column.name === "acquisition_cost" && typeof value === "number") {
          td.textContent = usd.format(value);
          td.classList.add("db-money");
        } else if (value === null && selected === "loans" && column.name === "returned_on") {
          td.textContent = "On loan";
          td.title = "returned_on is NULL";
        } else {
          td.textContent = catalog && value === null ? "—" : cellValue(value);
          if (value === null || value === "") td.classList.add("db-empty-value");
          if (catalog && value === null) td.title = "No recorded value";
        }
        if (["title", "description", "label", "display_name"].includes(column.name)) td.classList.add("db-prose");
        tr.append(td);
      }
      return tr;
    });
    table.tBodies[0].replaceChildren(...rows);
    byId("caption").textContent = "Rows in " + selected;
    byId("column-count").textContent = (data.kind === "view" ? "SQLite view · " : "") + quantity(columns.length, "column");
    grid.hidden = footer.hidden = false;
    grid.scrollLeft = 0;
    updateScrollHint();
    offset = data.offset;
    const end = offset + rows.length;
    byId("range").textContent = rows.length
      ? "Rows " + (offset + 1).toLocaleString() + "–" + end.toLocaleString() + " of " + data.rowCount.toLocaleString()
      : "0 rows";
    prev.disabled = offset === 0;
    next.disabled = end >= data.rowCount;
    showMessage(rows.length ? "" : "This table has no rows.");
    const entry = tables.find((item) => item.name === selected);
    if (entry && entry.rowCount !== data.rowCount) {
      entry.rowCount = data.rowCount;
      renderCatalog();
    }
  }

  async function loadPage(name, start) {
    const token = ++request;
    const sameTable = name === selected;
    selected = name;
    byId("table-title").textContent = tableLabel(name);
    byId("description").textContent = descriptions.get(name) || "";
    byId("description").hidden = !descriptions.has(name);
    updateTableButtons();
    if (!sameTable) {
      byId("column-count").textContent = "";
      grid.hidden = footer.hidden = true;
    }
    prev.disabled = next.disabled = true;
    showMessage("Loading rows…");
    try {
      const params = new URLSearchParams({ offset: String(start), limit: String(PAGE_SIZE) });
      const data = await api("/api/database/" + encodeURIComponent(name) + "?" + params);
      if (token !== request) return;
      // External edits can remove the last page between visits.
      if (!data.rows.length && start > 0) {
        const lastPage = Math.max(0, Math.ceil(data.rowCount / PAGE_SIZE) - 1);
        if (lastPage * PAGE_SIZE < start) return loadPage(name, lastPage * PAGE_SIZE);
      }
      renderPage(data);
    } catch (error) {
      if (token !== request) return;
      grid.hidden = footer.hidden = true;
      showMessage(error.message, true);
    }
  }

  async function refresh() {
    const token = ++request;
    prev.disabled = next.disabled = true;
    showMessage("Loading tables…");
    try {
      const data = await api("/api/database");
      if (token !== request) return;
      tables = data.tables;
      renderCatalog();
      if (!tables.length) {
        selected = "";
        offset = 0;
        byId("table-title").textContent = "Table contents";
        byId("column-count").textContent = "";
        byId("description").hidden = grid.hidden = footer.hidden = true;
        showMessage("This database has no tables.");
        return;
      }
      const sameTable = tables.some((entry) => entry.name === selected);
      const first = tables.find((entry) => entry.name === "library_catalog") || tables[0];
      await loadPage(sameTable ? selected : first.name, sameTable ? offset : 0);
    } catch (error) {
      if (token !== request) return;
      grid.hidden = footer.hidden = true;
      showMessage(error.message, true);
    }
  }

  tableList.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-name]");
    if (button) loadPage(button.dataset.name, 0);
  });
  picker.addEventListener("change", () => loadPage(picker.value, 0));
  prev.addEventListener("click", () => loadPage(selected, Math.max(0, offset - PAGE_SIZE)));
  next.addEventListener("click", () => loadPage(selected, offset + PAGE_SIZE));
  byId("refresh").addEventListener("click", refresh);
  return { refresh };
}
