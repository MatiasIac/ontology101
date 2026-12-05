// A query consists of a starting class, an optional record, and a typed path.
// Only the server compiles this description into SQL.
const MAX_STEPS = 6;
let mount;
let graph;
let state;

function availableSteps(classId) {
  const options = [];
  for (const property of graph.properties) {
    if (property.source === classId) {
      options.push({
        property: property.id,
        reverse: false,
        target: property.target,
      });
    }
    if (property.target === classId) {
      options.push({
        property: property.id,
        reverse: true,
        target: property.source,
      });
    }
  }
  return options;
}

function sameStep(left, right) {
  return left.property === right.property && left.reverse === right.reverse;
}

function classLabel(id) {
  return graph.classes.find((item) => item.id === id)?.label || id;
}

function normalize() {
  if (!graph.classes.some((item) => item.id === state.start)) {
    state.start = graph.classes[0]?.id || "";
  }
  if (
    !graph.entities.some(
      (item) => item.classId === state.start && item.id === state.record,
    )
  ) {
    state.record = "";
  }
  let current = state.start;
  const valid = [];
  for (const step of state.steps) {
    const match = availableSteps(current).find((option) =>
      sameStep(option, step),
    );
    if (!match) break;
    valid.push(match);
    current = match.target;
  }
  state.steps = valid;
}

function selectField(container, name, label, options, value, change) {
  const wrapper = document.createElement("label");
  wrapper.className = "builder-field";
  const title = document.createElement("span");
  title.textContent = label;
  const select = document.createElement("select");
  select.id = "builder-" + name;
  for (const [key, caption] of options) {
    select.add(new Option(caption, key));
  }
  select.value = value;
  select.addEventListener("change", () => change(select.value));
  wrapper.append(title, select);
  container.append(wrapper);
}

function button(label, action) {
  const node = document.createElement("button");
  node.type = "button";
  node.className = "button light";
  node.textContent = label;
  node.addEventListener("click", action);
  return node;
}

function stepKey(step) {
  return (step.reverse ? "in:" : "out:") + step.property;
}

function render(focusId) {
  normalize();
  mount.replaceChildren();
  const fragment = document.createDocumentFragment();
  selectField(
    fragment,
    "start",
    "Starting class",
    graph.classes.map((c) => [c.id, c.label]),
    state.start,
    (value) => {
      state.start = value;
      render("builder-start");
    },
  );
  const records = graph.entities.filter((item) => item.classId === state.start);
  selectField(
    fragment,
    "record",
    "Starting record",
    [["", "All records"], ...records.map((e) => [e.id, e.label])],
    state.record,
    (value) => {
      state.record = value;
    },
  );

  let from = state.start;
  state.steps.forEach((step, index) => {
    const row = document.createElement("div");
    row.className = "builder-step";
    const options = availableSteps(from);
    const labels = options.map((option) => {
      const prop = graph.properties.find((p) => p.id === option.property);
      const direction = option.reverse ? " (inverse)" : "";
      return [
        stepKey(option),
        prop.label + direction + " · " + classLabel(option.target),
      ];
    });
    selectField(
      row,
      "step-" + index,
      "From " + classLabel(from),
      labels,
      stepKey(step),
      (key) => {
        state.steps[index] = options.find((option) => stepKey(option) === key);
        render("builder-step-" + index);
      },
    );
    const remove = button("Remove", () => {
      state.steps.splice(index);
      render("builder-add");
    });
    remove.className = "builder-remove";
    remove.setAttribute(
      "aria-label",
      "Remove step " + (index + 1) + " and all following steps",
    );
    row.append(remove);
    fragment.append(row);
    from = step.target;
  });
  const next = availableSteps(from);
  if (next.length && state.steps.length < MAX_STEPS) {
    const add = button("Add relationship", () => {
      state.steps.push(next.find((option) => !option.reverse) || next[0]);
      render("builder-step-" + (state.steps.length - 1));
    });
    add.id = "builder-add";
    fragment.append(add);
  }
  const label = classLabel(from);
  selectField(
    fragment,
    "result",
    "Result",
    [
      ["list", "List " + label + " records"],
      ["count", "Count distinct " + label + " records"],
    ],
    state.count ? "count" : "list",
    (value) => {
      state.count = value === "count";
    },
  );
  mount.append(fragment);
  if (focusId) document.getElementById(focusId)?.focus();
}

export function initializeBuilder(element, latestGraph) {
  mount = element;
  graph = latestGraph;
  if (!state) {
    state = {
      start: "work",
      record: "earthsea",
      steps: [{ property: "written_by", reverse: false }],
      count: false,
    };
  }
  const previousFocus = mount.contains(document.activeElement)
    ? document.activeElement.id
    : "";
  render(previousFocus);
}

export function readBuilderPlan() {
  if (!state?.start) throw new Error("Add a class to build a query.");
  return {
    start: state.start,
    steps: state.steps.map(({ property, reverse }) => ({ property, reverse })),
    filters: state.record ? [{ at: 0, value: state.record }] : [],
    select: state.steps.length,
    count: state.count,
  };
}
