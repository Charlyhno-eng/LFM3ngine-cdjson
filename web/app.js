const engineSettings = document.querySelector("#engine-settings");
const engineSource = document.querySelector("#engine-source");
const applyEngine = document.querySelector("#apply-engine");
const engineStatus = document.querySelector("#engine-status");
const form = document.querySelector("#generation");
const exampleSelect = document.querySelector("#example");
const promptInput = document.querySelector("#prompt");
const schemaInput = document.querySelector("#schema");
const generate = document.querySelector("#generate");
const copy = document.querySelector("#copy");
const empty = document.querySelector("#empty");
const resultView = document.querySelector("#result-view");
const result = document.querySelector("#result");
const status = document.querySelector("#status");
const metrics = {
  ttft: document.querySelector("#ttft"),
  rate: document.querySelector("#rate"),
  tokens: document.querySelector("#tokens"),
  elapsed: document.querySelector("#elapsed"),
};
const number = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const integer = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });

let examples = [];
let rawOutput = "";

function showStatus(message, error = false) {
  status.textContent = message;
  status.toggleAttribute("data-error", error);
}

function showEngineStatus(message, error = false) {
  engineStatus.textContent = message;
  engineStatus.toggleAttribute("data-error", error);
}

async function loadEngine() {
  try {
    const response = await fetch("/api/engine");
    if (!response.ok) {
      throw new Error("Could not read the engine configuration.");
    }
    const { source, ready } = await response.json();
    if (!engineSource.value) {
      engineSource.value = source;
    }
    showEngineStatus(ready ? "Engine ready." : "Choose the local LFM3ngine source folder to build the extension.");
  } catch (error) {
    showEngineStatus(error.message, true);
  }
}

engineSettings.addEventListener("submit", async (event) => {
  event.preventDefault();
  applyEngine.disabled = true;
  engineSource.disabled = true;
  generate.disabled = true;
  engineSettings.setAttribute("aria-busy", "true");
  showEngineStatus("Building the extension. The first build can take a few minutes.");

  try {
    const response = await fetch("/api/engine", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: engineSource.value }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error);
    }
    engineSource.value = data.source;
    showEngineStatus("Engine ready.");
  } catch (error) {
    showEngineStatus(error.message, true);
  } finally {
    engineSettings.removeAttribute("aria-busy");
    applyEngine.disabled = false;
    engineSource.disabled = false;
    generate.disabled = false;
  }
});

function loadExample() {
  const example = examples[exampleSelect.value];
  if (example) {
    promptInput.value = example.prompt;
    schemaInput.value = example.schema;
    promptInput.scrollTop = 0;
    schemaInput.scrollTop = 0;
  }
}

async function loadExamples() {
  try {
    const response = await fetch("/api/examples");
    if (!response.ok) {
      throw new Error("Could not load examples.");
    }
    ({ examples } = await response.json());
    const groups = new Map();
    examples.forEach(({ title, size }, index) => {
      if (!groups.has(size)) {
        const group = document.createElement("optgroup");
        group.label = size;
        groups.set(size, group);
      }
      groups.get(size).append(new Option(title, index));
    });
    exampleSelect.replaceChildren(...groups.values());
    exampleSelect.disabled = generate.disabled;
    if (!promptInput.value && !schemaInput.value) {
      loadExample();
    }
  } catch {
    exampleSelect.options[0].text = "Examples unavailable";
  }
}

function showMetrics(data) {
  metrics.ttft.textContent = data ? (
    data.ttft_seconds < 1
      ? `${integer.format(data.ttft_seconds * 1000)} ms`
      : `${number.format(data.ttft_seconds)} s`
  ) : "—";
  metrics.rate.textContent = data?.tokens_per_second == null ? "—" : number.format(data.tokens_per_second);
  metrics.tokens.textContent = data ? integer.format(data.tokens) : "—";
  metrics.elapsed.textContent = data ? `${number.format(data.seconds)} s` : "—";
}

function renderJSON(output) {
  // Format the original tokens to preserve numeric precision and string escapes.
  const parts = output.match(/"(?:\\.|[^"\\])*"|[{}\[\],:]|[^\s{}\[\],:]+/g) ?? [];
  const fragment = document.createDocumentFragment();
  let depth = 0;
  const newline = () => fragment.append("\n" + "  ".repeat(depth));

  parts.forEach((part, index) => {
    const previous = parts[index - 1];
    const next = parts[index + 1];
    if (part === "}" || part === "]") {
      depth--;
      if (previous !== "{" && previous !== "[") {
        newline();
      }
    }

    if (part.startsWith('"') || /^[\d-]/.test(part) || /^(true|false|null)$/.test(part)) {
      const token = document.createElement("span");
      token.className = next === ":" ? "json-key" : part.startsWith('"') ? "json-string" : "json-value";
      token.textContent = part;
      fragment.append(token);
    } else {
      fragment.append(part === ":" ? ": " : part);
    }

    if (part === "{" || part === "[") {
      depth++;
      if (next !== "}" && next !== "]") {
        newline();
      }
    } else if (part === ",") {
      newline();
    }
  });
  result.replaceChildren(fragment);
  resultView.hidden = false;
  resultView.scrollTop = 0;
  empty.hidden = true;
}

exampleSelect.addEventListener("change", loadExample);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  generate.disabled = true;
  applyEngine.disabled = true;
  exampleSelect.disabled = true;
  copy.disabled = true;
  rawOutput = "";
  result.textContent = "";
  resultView.hidden = true;
  empty.hidden = false;
  form.setAttribute("aria-busy", "true");
  generate.textContent = "Generating…";
  showMetrics();
  showStatus("Generating JSON…");

  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: promptInput.value,
        schema: schemaInput.value,
        max_tokens: examples[exampleSelect.value]?.max_tokens,
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error);
    }
    rawOutput = data.output;
    renderJSON(rawOutput);
    showMetrics(data);
    copy.disabled = false;
    showStatus("Generation complete.");
  } catch (error) {
    showStatus(error.message, true);
  } finally {
    form.removeAttribute("aria-busy");
    generate.disabled = false;
    generate.textContent = "Generate JSON";
    applyEngine.disabled = false;
    exampleSelect.disabled = !examples.length;
  }
});

copy.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(rawOutput);
    showStatus("JSON copied.");
  } catch {
    showStatus("Could not copy the JSON.", true);
  }
});

loadEngine();
loadExamples();
