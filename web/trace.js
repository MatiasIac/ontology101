async function* readLines(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      pending += decoder.decode(value, { stream: !done });
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) if (line.trim()) yield line;
      if (done) {
        if (pending.trim()) yield pending;
        return;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function queryError(data, fallback) {
  const error = new Error(data?.error || fallback);
  error.data = data;
  return error;
}

export async function runTracedQuery(payload, onEvent) {
  const response = await fetch("/api/query", {
    method: "POST",
    headers: { Accept: "application/x-ndjson", "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw queryError(data, "The query request failed (HTTP " + response.status + ").");
  }
  if (!response.body) throw new Error("The server returned an empty trace.");
  for await (const line of readLines(response.body)) {
    let record;
    try {
      record = JSON.parse(line);
    } catch {
      throw new Error("The server returned an unreadable trace record.");
    }
    switch (record?.type) {
      case "event":
        onEvent(record.event);
        break;
      case "result":
        return record.result;
      case "error":
        throw queryError(record, "The query failed.");
      default:
        throw new Error("The server returned an unrecognized trace record.");
    }
  }
  throw new Error("The trace stream ended before the server reported the outcome.");
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

function eventBody(data) {
  if (typeof data === "string") return data;
  if (typeof data?.body === "string") {
    const { body, ...metadata } = data;
    return JSON.stringify(metadata, null, 2) + "\n\nRaw HTTP body\n" + body;
  }
  return JSON.stringify(data, null, 2);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const fallback = node("textarea", "sr", text);
    const previousFocus = document.activeElement;
    document.body.append(fallback);
    try {
      fallback.select();
      if (!document.execCommand("copy")) throw new Error("Clipboard unavailable");
    } finally {
      fallback.remove();
      previousFocus?.focus({ preventScroll: true });
    }
  }
}

export function initializeQueryTrace() {
  const byId = (id) => document.getElementById(id);
  const summary = byId("trace");
  const full = byId("full-trace");
  const summaryMode = byId("trace-summary-mode");
  const fullMode = byId("trace-full-mode");
  const output = byId("trace-console");
  const status = byId("trace-state");
  const jump = byId("trace-jump");
  const milestones = new Map();
  const copy = byId("copy-trace");
  const copyStatus = byId("copy-status");
  let entries = [];
  let failure = "";

  function selectFull(selected) {
    summary.hidden = selected;
    full.hidden = !selected;
    summaryMode.setAttribute("aria-pressed", String(!selected));
    fullMode.setAttribute("aria-pressed", String(selected));
  }
  summaryMode.onclick = () => selectFull(false);
  fullMode.onclick = () => selectFull(true);
  jump.onchange = () => {
    const entry = milestones.get(jump.value);
    if (!entry) return;
    output.scrollTop += entry.getBoundingClientRect().top - output.getBoundingClientRect().top;
    entry.focus({ preventScroll: true });
    jump.value = "";
  };

  copy.onclick = async () => {
    const transcript = ["Execution trace · " + status.textContent, ...entries];
    if (failure) transcript.push("Error: " + failure);
    try {
      await copyText(transcript.join("\n\n"));
      copyStatus.textContent = "Trace copied.";
    } catch {
      copyStatus.textContent = "Clipboard unavailable. Select and copy the console text.";
    }
  };

  function updateStatus(label) {
    status.textContent = label + " · " + entries.length + (entries.length === 1 ? " event" : " events");
    copy.disabled = !entries.length && !failure;
  }

  function appendOutput(element) {
    const follow = !full.hidden && output.scrollHeight - output.scrollTop - output.clientHeight < 12;
    output.append(element);
    if (follow) output.scrollTop = output.scrollHeight;
  }

  return {
    start() {
      entries = [];
      failure = "";
      milestones.clear();
      jump.options.length = 1;
      jump.disabled = true;
      copyStatus.textContent = "";
      output.replaceChildren(node("p", "console-note", "Waiting for the first event…"));
      output.scrollTop = 0;
      updateStatus("Running");
    },
    append(event) {
      const { seq, elapsedMs, stage, title, data } = event;
      const meta = "#" + String(seq).padStart(2, "0") + "  +" + elapsedMs + " ms  " + stage;
      const body = eventBody(data);
      const entry = document.createElement("article");
      entry.className = "trace-event";
      entry.tabIndex = -1;
      entry.setAttribute("aria-label", title);
      entry.append(node("p", "trace-event-meta", meta), node("h3", "", title), node("pre", "", body));
      if (!entries.length) output.replaceChildren();
      entries.push(meta + "  " + title + "\n" + body);
      appendOutput(entry);
      if (!milestones.has(title)) {
        milestones.set(title, entry);
        jump.add(new Option("#" + seq + " · " + title, title));
        jump.disabled = false;
      }
      updateStatus("Running");
    },
    finish(errorMessage) {
      failure = errorMessage || "";
      if (failure) {
        if (!entries.length) output.replaceChildren();
        appendOutput(node("p", "console-error", "Error: " + failure));
      }
      updateStatus(failure ? "Failed" : "Complete");
    },
  };
}
