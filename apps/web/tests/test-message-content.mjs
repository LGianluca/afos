// Focused rendering check: no Next server, backend, browser or provider calls.
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

const webRoot = fileURLToPath(new URL("../", import.meta.url));
// Keep the temporary module under webRoot so its ESM dependencies resolve normally.
const temporary = await mkdtemp(join(webRoot, ".message-content-"));
try {
  const source = await readFile(new URL("../src/lib/components/conversationWorkspace/messageContent.tsx", import.meta.url), "utf8");
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  });
  const modulePath = join(temporary, "messageContent.mjs");
  await writeFile(modulePath, outputText);
  const { MessageContent, safeExternalHref } = await import(pathToFileURL(modulePath).href);
  const render = content => renderToStaticMarkup(createElement(MessageContent, { content, className: "markdown", tableClassName: "tableScroll" }));

  const original = "## Checklist\n\n**Documenti** e *note* & dettagli.\n\n1. Preventivo\n2. Relazione\n   - Allegato\n\n| Voce | Stato |\n| --- | --- |\n| Relazione | Da completare |\n\n> Estratto della fonte.\n\n`codice`\n\n```text\n<script>example</script>\n```";
  const html = render(original);
  assert.match(html, /<h3>Checklist<\/h3>/);
  assert.match(html, /<strong>Documenti<\/strong>/);
  assert.match(html, /<em>note<\/em>/);
  assert.match(html, /<ol>[\s\S]*<ul>/);
  assert.match(html, /role="region" aria-label="Tabella nella risposta" tabindex="0"/);
  assert.match(html, /<th scope="col">Voce<\/th>/);
  assert.match(html, /<td>Da completare<\/td>/);
  assert.match(html, /<blockquote>/);
  assert.match(html, /&lt;script&gt;example&lt;\/script&gt;/);
  assert.equal(render(original), html, "reopening persisted content renders identically");

  const links = render("[Fonte](https://example.org/bando?q=1#articolo) e https://example.org/allegato.pdf");
  assert.equal((links.match(/<a /g) ?? []).length, 2);
  assert.equal((links.match(/rel="noopener noreferrer"/g) ?? []).length, 2);
  assert.match(links, /href="https:\/\/example.org\/bando\?q=1#articolo"/);

  for (const url of ["javascript:alert(1)", "data:text/html,test", "http://example.org", "//example.org", "https://name:secret@example.org", "https://example.org\n/path", "/internal", "#invented-source"]) {
    assert.equal(safeExternalHref(url), undefined, `reject ${url}`);
  }
  assert.equal(safeExternalHref("https://example.org/bando"), "https://example.org/bando");
  const hostile = render('[script](javascript:alert%281%29) [data](data:text/html,test) [credenziali](https://name:secret@example.org)\n\n<img src="https://example.org/tracker" onerror="alert(1)">\n\n<script>alert(1)</script>\n\n![Grafico](https://example.org/tracker.png)');
  assert.doesNotMatch(hostile, /<(?:a|img|script|iframe)\b|onerror=/i);
  assert.match(hostile, /\[Immagine: Grafico\]/);
  const incomplete = render("| tabella incompleta\n\n**grassetto non chiuso");
  assert.match(incomplete, /tabella incompleta/);
  assert.match(incomplete, /grassetto non chiuso/);
  console.log("Message content: formatting, tables, links, inactive HTML/images, incomplete Markdown and stable reopening passed.");
} finally {
  await rm(temporary, { recursive: true, force: true });
}
