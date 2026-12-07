# Client Web

Public page where anyone can ask about HBntory's products and stock (no login). It's static HTML, CSS and JS (no build step) served by nginx, which also proxies `/api/ask` and `/api/question-types` to the AI Query Service on the same origin. See docs/06.

```
public/index.html   the page: input, Ask button, example questions, answer area
public/app.js       UI: loading state with a timer, answers, errors, example chips
public/api.js       POST /api/ask with a 120 s timeout; every failure -> a readable message
public/render.js    the answer's light Markdown -> HTML, escaping everything first
public/style.css    light and dark themes, phone layout
nginx.conf          static files, /api proxy, rate limit (10/min per IP), security headers
tests/              node --test (renderer and API client)
```

Run it with the rest of the stack: `docker compose up --build`, then open http://localhost:8080.

Tests: `node --test tests/` (Node 20+, no dependencies).
