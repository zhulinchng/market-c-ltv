// Parses every fenced ```mermaid block in the project documentation with the
// Mermaid parser and exits non-zero if any block fails to parse.
import { readFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), "..");
const documents = [
  "README.md",
  "RUNBOOK.md",
  "docs/ARCHITECTURE.md",
  "docs/executive_summary.md",
  "docs/ai_prompt_log/ai_prompts_log.md",
];

// Mermaid reads window and document at import time, so the DOM globals must
// exist before the module is loaded.
const dom = new JSDOM("<!doctype html><html><body></body></html>");
globalThis.window = dom.window;
globalThis.document = dom.window.document;
const { default: mermaid } = await import("mermaid");
mermaid.initialize({ startOnLoad: false });

/** Returns each mermaid block as { file, line, source }, with line the opening fence line. */
function extractMermaidBlocks(file, text) {
  const blocks = [];
  const lines = text.split("\n");
  let open = null;
  lines.forEach((line, index) => {
    if (open === null) {
      if (/^\s*```mermaid\s*$/.test(line)) {
        open = { file, line: index + 1, body: [] };
      }
    } else if (/^\s*```\s*$/.test(line)) {
      blocks.push({ file, line: open.line, source: open.body.join("\n") });
      open = null;
    } else {
      open.body.push(line);
    }
  });
  if (open !== null) {
    throw new Error(`${file}:${open.line}: mermaid fence is never closed`);
  }
  return blocks;
}

const blocks = documents.flatMap((document) =>
  extractMermaidBlocks(document, readFileSync(join(repoRoot, document), "utf8")),
);
if (blocks.length === 0) {
  console.error("No mermaid blocks found; expected at least one.");
  process.exit(1);
}

let failures = 0;
for (const block of blocks) {
  const location = `${relative(repoRoot, join(repoRoot, block.file))}:${block.line}`;
  try {
    const { diagramType } = await mermaid.parse(block.source);
    console.log(`OK   ${location} ${diagramType}`);
  } catch (error) {
    failures += 1;
    console.log(`FAIL ${location} ${error.message.split("\n")[0]}`);
  }
}

console.log(`${blocks.length - failures}/${blocks.length} mermaid blocks parsed`);
process.exit(failures === 0 ? 0 : 1);
