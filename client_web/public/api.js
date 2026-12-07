// Talks to the AI Query Service through nginx (same origin: /api/...).
// Every failure becomes an AskError with a message a person can act on.

export const TIMEOUT_MS = 120_000;
export const MAX_CHARS = 500;

export class AskError extends Error {
  constructor(message, requestId = null) {
    super(message);
    this.requestId = requestId;
  }
}

export const MESSAGES = {
  empty: "Please type a question first.",
  tooLong: `Please keep the question under ${MAX_CHARS} characters.`,
  offline: "Can't reach the assistant. Check your connection and try again.",
  timeout: "The assistant took too long to answer. Please try again.",
  busy: "You're asking too quickly. Please wait a few seconds and try again.",
  down: "The assistant is unavailable right now. Please try again in a few minutes.",
};

export function checkQuestion(question) {
  const q = question.trim();
  if (!q) throw new AskError(MESSAGES.empty);
  if (q.length > MAX_CHARS) throw new AskError(MESSAGES.tooLong);
  return q;
}

export async function askQuestion(question, { fetchImpl = fetch, timeoutMs = TIMEOUT_MS } = {}) {
  const q = checkQuestion(question);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  let response;
  try {
    response = await fetchImpl("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ question: q }),
      signal: controller.signal,
    });
  } catch (err) {
    throw new AskError(err?.name === "AbortError" ? MESSAGES.timeout : MESSAGES.offline);
  } finally {
    clearTimeout(timer);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null; // e.g. nginx's HTML 502 page when the AI service is down
  }
  const requestId = body?.request_id ?? response.headers.get("X-Request-ID");

  if (response.ok && typeof body?.answer === "string") {
    return { answer: body.answer, requestId, toolCalls: body.tool_calls ?? null };
  }
  if (response.status === 429) throw new AskError(MESSAGES.busy, requestId);
  // 422 and 503 carry a human-readable `answer` written by the service. Anything else
  // (nginx's 502/504 when the AI service can't be reached) means it's unavailable.
  if (typeof body?.answer === "string" && body.answer) throw new AskError(body.answer, requestId);
  throw new AskError(MESSAGES.down, requestId);
}

export async function loadExamples({ fetchImpl = fetch } = {}) {
  try {
    const response = await fetchImpl("/api/question-types");
    if (!response.ok) return null;
    const types = await response.json();
    return types.flatMap((t) => t.examples.slice(0, 1).map((example) => ({ title: t.title, example })));
  } catch {
    return null;
  }
}
