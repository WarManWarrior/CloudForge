"use strict";

/**
 * CloudForge native Express.js telemetry middleware (Q-07).
 * - Resolves canonical route templates pre-dispatch for admission control.
 * - Excludes /metrics from route counting and admission control.
 */
function compileExpressPattern(pattern) {
  const escaped = pattern
    .replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    .replace(/:([A-Za-z0-9_]+)/g, "[^/]+");
  return new RegExp(`^${escaped}/?$`);
}

function extractAppRoutes(app) {
  const stack = (app && app._router && app._router.stack) || [];
  const compiled = [];
  for (const layer of stack) {
    if (layer.route && layer.route.path) {
      const methods = Object.keys(layer.route.methods || {}).map((m) => m.toUpperCase());
      compiled.push({
        template: layer.route.path,
        methods,
        regex: compileExpressPattern(layer.route.path),
      });
    }
  }
  return compiled;
}

const EXEMPT_PATHS = new Set(["/metrics", "/health", "/healthz", "/readyz", "/ping"]);

function createTelemetryMiddleware({
  app,
  admissionChecker = null,
  admissionReleaser = null,
  metricsPath = "/metrics",
  windowSeconds = 5,
} = {}) {
  const totalCounts = new Map();
  let windowCounts = new Map();
  let windowUnknown = 0;

  let cachedRoutes = null;

  function resolveTemplate(method, reqPath) {
    if (!cachedRoutes && app) {
      cachedRoutes = extractAppRoutes(app);
    }
    if (cachedRoutes) {
      for (const entry of cachedRoutes) {
        if (entry.methods.includes(method) && entry.regex.test(reqPath)) {
          return entry.template;
        }
      }
    }
    return "__unmatched__";
  }

  function record(method, template) {
    const key = `express:${method}:${template}`;
    totalCounts.set(key, (totalCounts.get(key) || 0) + 1);
    if (template === "__unmatched__") {
      windowUnknown += 1;
    } else {
      windowCounts.set(key, (windowCounts.get(key) || 0) + 1);
    }
  }

  function renderMetrics() {
    const lines = [
      "# HELP cloudforge_route_requests_total Total HTTP requests per canonical route.",
      "# TYPE cloudforge_route_requests_total counter",
    ];
    for (const [key, cnt] of Array.from(totalCounts.entries()).sort()) {
      const [fw, method, ...rest] = key.split(":");
      const route = rest.join(":");
      lines.push(
        `cloudforge_route_requests_total{framework="${fw}",method="${method}",route="${route}"} ${cnt}`
      );
    }
    return `${lines.join("\n")}\n`;
  }

  function snapshotWindow() {
    const rates = {};
    for (const [k, cnt] of windowCounts.entries()) {
      rates[k] = cnt / windowSeconds;
    }
    const unknownRps = windowUnknown / windowSeconds;
    windowCounts = new Map();
    windowUnknown = 0;
    return {
      tau_seconds: windowSeconds,
      route_rates_rps: rates,
      unknown_route_rps: unknownRps,
    };
  }

  function middleware(req, res, next) {
    const method = (req.method || "GET").toUpperCase();
    if (req.path === metricsPath && method === "GET") {
      res.setHeader("Content-Type", "text/plain; version=0.0.4; charset=utf-8");
      res.status(200).send(renderMetrics());
      return;
    }

    const template = resolveTemplate(method, req.path);
    const routeId = `express:${method}:${template}`;
    const isExempt = EXEMPT_PATHS.has(req.path) || EXEMPT_PATHS.has(template);

    if (!isExempt && typeof admissionChecker === "function" && !admissionChecker(routeId)) {
      res.setHeader("Retry-After", "5");
      res.status(429).json({ detail: "Too Many Requests" });
      return;
    }

    let released = false;
    const releaseOnce = () => {
      if (!released) {
        released = true;
        if (!isExempt && typeof admissionReleaser === "function") {
          admissionReleaser(routeId);
        }
      }
    };

    res.on("finish", () => {
      releaseOnce();
      const finalTemplate =
        req.route && req.route.path
          ? `${req.baseUrl || ""}${req.route.path}`
          : template;
      record(method, finalTemplate);
    });
    res.on("close", releaseOnce);
    next();
  }

  middleware.renderMetrics = renderMetrics;
  middleware.snapshotWindow = snapshotWindow;
  middleware.refreshRoutes = () => {
    cachedRoutes = app ? extractAppRoutes(app) : [];
  };
  return middleware;
}

module.exports = { createTelemetryMiddleware };
