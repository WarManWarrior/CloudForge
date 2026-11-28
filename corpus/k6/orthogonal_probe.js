import http from "k6/http";
import { check } from "k6";
import { Counter } from "k6/metrics";

const routes = JSON.parse(__ENV.ROUTES_JSON);
const targetIdx = Number(__ENV.TARGET_INDEX || 0);
const targetVus = Number(__ENV.TARGET_VUS || 2);
const baselineVus = Number(__ENV.BASELINE_VUS || 0);
const duration = __ENV.K6_DURATION || "5s";

const routeCounters = routes.map((_, idx) => new Counter(`route_reqs_${idx}`));

const scenarios = {
  target_route: {
    executor: "constant-vus",
    vus: targetVus,
    duration: duration,
    exec: "hitTarget",
  },
};

if (baselineVus > 0 && routes.length > 1) {
  scenarios.baseline_routes = {
    executor: "constant-vus",
    vus: baselineVus,
    duration: duration,
    exec: "hitBaseline",
  };
}

export const options = {
  scenarios: scenarios,
  discardResponseBodies: true,
};

function sendRequest(idx) {
  const r = routes[idx];
  let res;
  if ((r.method || "GET").toUpperCase() === "POST") {
    res = http.post(r.url, r.payload || "{}", {
      headers: { "Content-Type": "application/json" },
    });
  } else {
    res = http.get(r.url);
  }
  routeCounters[idx].add(1);
  check(res, { "status is 200": (resp) => resp.status === 200 });
}

export function hitTarget() {
  sendRequest(targetIdx);
}

export default function () {
  hitTarget();
}

export function hitBaseline() {
  const others = [];
  for (let i = 0; i < routes.length; i += 1) {
    if (i !== targetIdx) others.push(i);
  }
  if (others.length === 0) return;
  const pick = others[(__ITER + __VU) % others.length];
  sendRequest(pick);
}
