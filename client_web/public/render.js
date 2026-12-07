// Turns the assistant's answer (light Markdown) into safe HTML.
// Everything is HTML-escaped FIRST; only then are our own tags added, so text
// from the answer can never become markup or script.

export function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function inline(escaped) {
  return escaped
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
}

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;

export function renderAnswer(text) {
  const html = [];
  let list = null; // "ul" | "ol" | null
  let paragraph = [];

  const flushParagraph = () => {
    if (paragraph.length) html.push(`<p>${paragraph.join("<br>")}</p>`);
    paragraph = [];
  };
  const closeList = () => {
    if (list) html.push(`</${list}>`);
    list = null;
  };

  for (const raw of String(text ?? "").split(/\r?\n/)) {
    const line = inline(escapeHtml(raw));
    const bullet = raw.match(BULLET);
    const numbered = raw.match(NUMBERED);
    const kind = bullet ? "ul" : numbered ? "ol" : null;

    if (kind) {
      flushParagraph();
      if (list !== kind) {
        closeList();
        html.push(`<${kind}>`);
        list = kind;
      }
      html.push(`<li>${inline(escapeHtml((bullet || numbered)[1]))}</li>`);
    } else if (!raw.trim()) {
      flushParagraph();
      closeList();
    } else if (HEADING.test(raw)) {
      flushParagraph();
      closeList();
      html.push(`<p><strong>${inline(escapeHtml(raw.match(HEADING)[1]))}</strong></p>`);
    } else {
      closeList();
      paragraph.push(line);
    }
  }
  flushParagraph();
  closeList();
  return html.join("");
}
