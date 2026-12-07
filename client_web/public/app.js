import { askQuestion, checkQuestion, loadExamples, AskError, MAX_CHARS } from "./api.js";
import { renderAnswer } from "./render.js";

// Shown if the service's own list can't be loaded.
const FALLBACK_EXAMPLES = [
  { title: "Product details", example: "How much is the Holberton Student Laptop 14?" },
  { title: "Where a product is available", example: "Which branches have the mechanical keyboard?" },
  { title: "What a branch has", example: "What products are available in Guadalajara?" },
  { title: "Branches for a shopping list", example: "I need 3 student laptops and 5 wireless mice. Which branch should I go to?" },
];

const $ = (id) => document.getElementById(id);
const form = $("ask-form");
const input = $("question");
const button = $("ask-button");
const counter = $("counter");
const result = $("result");
const loading = $("loading");
const elapsed = $("elapsed");
const answerBox = $("answer");
const errorBox = $("error");
const debug = $("debug");
const debugList = $("debug-list");

let busy = false;

function show(el, visible) {
  el.hidden = !visible;
}

function setBusy(value) {
  busy = value;
  button.disabled = value;
  button.textContent = value ? "Asking…" : "Ask";
  result.setAttribute("aria-busy", String(value));
}

function showError(message, requestId) {
  errorBox.textContent = message;
  if (requestId) {
    const ref = document.createElement("span");
    ref.className = "ref";
    ref.textContent = ` (reference: ${requestId})`;
    errorBox.append(ref);
  }
  show(errorBox, true);
}

function showDebug(toolCalls) {
  debugList.replaceChildren(
    ...toolCalls.map((call) => {
      const li = document.createElement("li");
      li.textContent = `${call.tool}(${JSON.stringify(call.arguments)}) → ${call.ok ? "ok" : call.error} · ${call.ms} ms`;
      return li;
    }),
  );
  show(debug, toolCalls.length > 0);
}

async function ask(question) {
  if (busy) return;
  try {
    question = checkQuestion(question);
  } catch (err) {
    show(result, true);
    $("asked").textContent = question.trim() || "—";
    [answerBox, loading, debug].forEach((el) => show(el, false));
    showError(err.message);
    input.focus();
    return;
  }

  $("asked").textContent = question;
  show(result, true);
  [answerBox, errorBox, debug].forEach((el) => show(el, false));
  show(loading, true);
  setBusy(true);

  const started = Date.now();
  elapsed.textContent = "0";
  const ticker = setInterval(() => {
    elapsed.textContent = String(Math.floor((Date.now() - started) / 1000));
  }, 1000);

  try {
    const { answer, toolCalls } = await askQuestion(question);
    answerBox.innerHTML = renderAnswer(answer); // escaped inside renderAnswer
    show(answerBox, true);
    if (toolCalls) showDebug(toolCalls);
  } catch (err) {
    showError(err instanceof AskError ? err.message : "Something went wrong. Please try again.", err.requestId);
  } finally {
    clearInterval(ticker);
    show(loading, false);
    setBusy(false);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask(input.value);
});

input.addEventListener("input", () => {
  counter.textContent = String(input.value.length);
  counter.parentElement.classList.toggle("over", input.value.length >= MAX_CHARS);
});

async function renderExamples() {
  const examples = (await loadExamples()) ?? FALLBACK_EXAMPLES;
  $("examples").replaceChildren(
    ...examples.map(({ title, example }) => {
      const li = document.createElement("li");
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip";
      chip.title = title;
      chip.textContent = example;
      chip.addEventListener("click", () => {
        input.value = example;
        input.dispatchEvent(new Event("input"));
        ask(example);
      });
      li.append(chip);
      return li;
    }),
  );
}

renderExamples();
input.focus();
