// Run with: node --test tests/   (from client_web/)
import { test } from "node:test";
import assert from "node:assert/strict";

import { renderAnswer, escapeHtml } from "../public/render.js";
import { askQuestion, checkQuestion, loadExamples, AskError, MESSAGES } from "../public/api.js";

// ---------- rendering ----------
test("answers are escaped before any formatting", () => {
  const html = renderAnswer('<img src=x onerror=alert(1)> **<b>x</b>** `<script>`');
  assert.ok(!html.includes("<img") && !html.includes("<script>") && !html.includes("<b>"));
  assert.ok(html.includes("&lt;img") && html.includes("<strong>&lt;b&gt;x&lt;/b&gt;</strong>"));
  assert.ok(html.includes("<code>&lt;script&gt;</code>"));
});

test("bold, code, bullets and numbered lists", () => {
  const html = renderAnswer(
    "The **Laptop** (`HB-LAP-1001`) is at:\n\n* **MTY-01**: 14 units\n- CDMX-01: 2 units\n\n1. First\n2. Second",
  );
  assert.equal(
    html,
    "<p>The <strong>Laptop</strong> (<code>HB-LAP-1001</code>) is at:</p>" +
      "<ul><li><strong>MTY-01</strong>: 14 units</li><li>CDMX-01: 2 units</li></ul>" +
      "<ol><li>First</li><li>Second</li></ol>",
  );
});

test("plain lines stay one paragraph with line breaks; headings become bold", () => {
  assert.equal(renderAnswer("Line one\nLine two"), "<p>Line one<br>Line two</p>");
  assert.equal(renderAnswer("### Details\nText"), "<p><strong>Details</strong></p><p>Text</p>");
  assert.equal(renderAnswer(""), "");
});

test("escapeHtml covers quotes", () => {
  assert.equal(escapeHtml(`"a'&`), "&quot;a&#39;&amp;");
});

// ---------- API client ----------
const json = (status, body, headers = {}) =>
  async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });

test("a question is trimmed and sent as JSON", async () => {
  let sent;
  const fetchImpl = async (url, options) => {
    sent = { url, options };
    return json(200, { answer: "Hi", request_id: "abc" })();
  };
  const result = await askQuestion("  Which branch?  ", { fetchImpl });
  assert.deepEqual(result, { answer: "Hi", requestId: "abc", toolCalls: null });
  assert.equal(sent.url, "/api/ask");
  assert.equal(sent.options.method, "POST");
  assert.deepEqual(JSON.parse(sent.options.body), { question: "Which branch?" });
});

test("debug tool calls are passed through when present", async () => {
  const calls = [{ tool: "get_branch_stock", arguments: {}, ok: true, error: null, ms: 3 }];
  const result = await askQuestion("q", { fetchImpl: json(200, { answer: "A", request_id: "r", tool_calls: calls }) });
  assert.deepEqual(result.toolCalls, calls);
});

test("empty and too-long questions never reach the network", async () => {
  const fetchImpl = async () => assert.fail("should not be called");
  await assert.rejects(askQuestion("   ", { fetchImpl }), { message: MESSAGES.empty });
  await assert.rejects(askQuestion("x".repeat(501), { fetchImpl }), { message: MESSAGES.tooLong });
  assert.equal(checkQuestion(" ok "), "ok");
});

const failures = [
  ["503 with the service's own message", json(503, { answer: "The assistant is unavailable right now.", request_id: "r1" }),
   "The assistant is unavailable right now.", "r1"],
  ["422 validation message", json(422, { answer: "Please type a question.", detail: [] }), "Please type a question.", null],
  ["429 from nginx", async () => new Response("<html>429</html>", { status: 429 }), MESSAGES.busy, null],
  ["502 HTML page from nginx", async () => new Response("<html>Bad Gateway</html>", { status: 502 }), MESSAGES.down, null],
  ["504 from nginx (AI service unreachable)", async () => new Response("", { status: 504 }), MESSAGES.down, null],
  ["network failure", async () => { throw new TypeError("Failed to fetch"); }, MESSAGES.offline, null],
  ["200 without an answer", json(200, { nope: true }), MESSAGES.down, null],
];

for (const [name, fetchImpl, message, requestId] of failures) {
  test(`failure: ${name}`, async () => {
    await assert.rejects(askQuestion("q", { fetchImpl }), (err) => {
      assert.ok(err instanceof AskError);
      assert.equal(err.message, message);
      assert.equal(err.requestId, requestId);
      return true;
    });
  });
}

test("the client gives up after its timeout", async () => {
  const fetchImpl = (url, { signal }) =>
    new Promise((_, reject) => signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));
  await assert.rejects(askQuestion("q", { fetchImpl, timeoutMs: 20 }), { message: MESSAGES.timeout });
});

test("examples come from the service, one per question type", async () => {
  const types = [
    { title: "Product details", examples: ["How much is X?", "Tell me about Y."] },
    { title: "Branches", examples: ["Where are you?"] },
  ];
  assert.deepEqual(await loadExamples({ fetchImpl: json(200, types) }), [
    { title: "Product details", example: "How much is X?" },
    { title: "Branches", example: "Where are you?" },
  ]);
  assert.equal(await loadExamples({ fetchImpl: async () => { throw new Error("down"); } }), null);
});
