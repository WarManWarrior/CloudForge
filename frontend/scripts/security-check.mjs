import { readdir, readFile } from "node:fs/promises";
import { extname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const sourceRoot = fileURLToPath(new URL("../src/", import.meta.url));
const forbidden = [
  ["dangerouslySetInnerHTML", /dangerouslySetInnerHTML/],
  ["browser persistent token storage", /\b(?:localStorage|sessionStorage)\b/],
  ["inline script", /<script(?![^>]*\bsrc=)[^>]*>/i],
  ["external CDN", /https:\/\/(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.)/i],
  ["Vite secret exposure", /import\.meta\.env\.VITE_(?:GEMINI|AWS|JWT|TOKEN|SECRET|PAT|GITHUB)/i],
];

async function* walk(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) {
      if (entry.name !== "test" && entry.name !== "__tests__") yield* walk(path);
    } else if (
      [".ts", ".tsx", ".html", ".css"].includes(extname(path)) &&
      !entry.name.includes(".test.")
    ) {
      yield path;
    }
  }
}

const errors = [];
for await (const path of walk(sourceRoot)) {
  const content = await readFile(path, "utf8");
  for (const [label, pattern] of forbidden) {
    if (pattern.test(content)) errors.push(`${relative(process.cwd(), path)}: ${label}`);
  }
}

if (errors.length) {
  console.error(errors.join("\n"));
  process.exitCode = 1;
} else {
  console.log("frontend security source checks: clean");
}

const nginxConfig = [
  await readFile(resolve(process.cwd(), "../deploy/aws/nginx.conf"), "utf8"),
  await readFile(
    resolve(process.cwd(), "../deploy/aws/default.conf.template"),
    "utf8",
  ),
].join("\n");
const scriptPolicy = nginxConfig.match(/script-src[^;"]+/)?.[0] ?? "";
const stylePolicy = nginxConfig.match(/style-src[^;"]+/)?.[0] ?? "";
const styleAttributePolicy = nginxConfig.match(/style-src-attr[^;"]+/)?.[0] ?? "";
const previewConfig = await readFile(
  resolve(process.cwd(), "vite.config.ts"),
  "utf8",
);
const configuredCsp = previewConfig.match(/const csp\s*=\s*"([^"]+)"/)?.[1] ?? "";
const productionCsp = nginxConfig.match(/Content-Security-Policy "([^"]+)"/)?.[1] ?? "";
if (!scriptPolicy.includes("'self'") || /unsafe-inline|unsafe-eval/.test(scriptPolicy)) {
  console.error("deploy/aws/nginx configuration: script-src must be self-only with no inline/eval allowance");
  process.exitCode = 1;
}
if (!stylePolicy.includes("'self'")) {
  console.error("deploy/aws/nginx configuration: style-src must allow only same-origin stylesheets");
  process.exitCode = 1;
}
if (styleAttributePolicy !== "style-src-attr 'unsafe-inline'") {
  console.error("deploy/aws/nginx configuration: Recharts style attributes must use the narrowly scoped style-src-attr policy");
  process.exitCode = 1;
}
if (configuredCsp !== productionCsp) {
  console.error("frontend CSP smoke header does not match deploy/aws/nginx configuration");
  process.exitCode = 1;
}

const builtIndex = resolve(process.cwd(), "dist/index.html");
try {
  const html = await readFile(builtIndex, "utf8");
  if (/<script(?![^>]*\bsrc=)[^>]*>/i.test(html)) {
    console.error("frontend/dist/index.html: inline script found in production build");
    process.exitCode = 1;
  }
  if (/https:\/\/(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.)/i.test(html)) {
    console.error("frontend/dist/index.html: external CDN asset found in production build");
    process.exitCode = 1;
  }
  const assetDirectory = resolve(process.cwd(), "dist/assets");
  for (const asset of await readdir(assetDirectory)) {
    if (extname(asset) !== ".js") continue;
    const javascript = await readFile(join(assetDirectory, asset), "utf8");
    if (/StressDataSwitch|CloudForge service 200/.test(javascript)) {
      console.error("frontend/dist: development stress fixtures leaked into production bundle");
      process.exitCode = 1;
    }
  }
} catch {
  // The source-only check runs before Vite builds. The CI job performs the
  // second check after npm run build.
}
