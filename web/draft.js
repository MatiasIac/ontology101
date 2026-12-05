// Generation is a preview. Only the second submit writes its reviewed definitions.
export function initializeDraft({ api, getGraph, onApplied }) {
  const byId = (id) => document.getElementById(id);
  const dialog = byId("draft-dialog");
  const form = byId("draft-form");
  const request = byId("draft-request");
  const review = byId("draft-review");
  const submit = byId("draft-submit");
  const label = byId("draft-class");
  const relationship = byId("draft-property");
  const existing = byId("draft-existing");
  const direction = byId("draft-direction");
  const progress = byId("draft-progress");
  const error = byId("draft-error");
  let pending = "";
  let revision = 0;

  function showReview(show) {
    request.hidden = request.disabled = show;
    review.hidden = review.disabled = !show;
    byId("draft-back").hidden = !show;
    byId("draft-title").textContent = show
      ? "Review ontology draft"
      : "Draft with Ollama";
    submit.textContent = show ? "Add to graph" : "Generate draft";
    error.textContent = "";
    progress.textContent = "";
  }

  function setPending(value) {
    pending = value;
    // A generation can be dismissed. Once the user applies, wait for the write to finish.
    const applying = value === "apply";
    submit.disabled = Boolean(value);
    byId("draft-close").disabled = applying;
    byId("draft-cancel").disabled = applying;
    byId("draft-back").disabled = applying;
    byId("draft-description").readOnly = value === "generate";
    review.disabled = review.hidden || applying;
  }

  function previewPath() {
    const newLabel = label.value.trim() || "New class";
    const other = existing.selectedOptions[0]?.textContent || "Existing class";
    const endpoints =
      direction.value === "to_new" ? [other, newLabel] : [newLabel, other];
    byId("draft-path").textContent =
      endpoints[0] +
      " → " +
      (relationship.value.trim() || "relationship") +
      " → " +
      endpoints[1];
  }

  function fillDraft(draft) {
    existing.replaceChildren(
      ...getGraph().classes.map((c) => new Option(c.label, c.id)),
    );
    for (const input of review.querySelectorAll("[name]")) {
      input.value = draft[input.name] ?? "";
    }
    showReview(true);
    previewPath();
    label.focus();
  }

  review.addEventListener("input", previewPath);
  byId("draft-back").onclick = () => {
    showReview(false);
    byId("draft-description").focus();
  };
  byId("draft-close").onclick = byId("draft-cancel").onclick = () =>
    dialog.close();
  dialog.addEventListener("cancel", (event) => {
    if (pending === "apply") event.preventDefault();
  });
  dialog.addEventListener("close", () => {
    revision++;
    setPending("");
  });

  form.onsubmit = async (event) => {
    event.preventDefault();
    if (pending) return;
    const current = ++revision;
    error.textContent = "";
    const generating = review.hidden;
    const payload = generating
      ? { description: byId("draft-description").value.trim() }
      : { draft: Object.fromEntries(new FormData(form)) };
    setPending(generating ? "generate" : "apply");
    progress.textContent = generating
      ? "Ollama is drafting a class and its relationship…"
      : "Adding the reviewed definitions…";
    try {
      const result = await api(
        generating ? "/api/draft" : "/api/draft/apply",
        payload,
      );
      if (!dialog.open || revision !== current) return;
      if (generating) {
        fillDraft(result.draft);
      } else {
        onApplied(result);
        dialog.close();
      }
    } catch (problem) {
      if (dialog.open && revision === current)
        error.textContent = problem.message;
    } finally {
      if (revision === current) {
        setPending("");
        progress.textContent = "";
      }
    }
  };

  return function openDraft() {
    revision++;
    form.reset();
    showReview(false);
    setPending("");
    dialog.showModal();
    byId("draft-description").focus();
  };
}
