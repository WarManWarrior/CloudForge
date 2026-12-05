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
    duration,
    exec: "hitTarget",
  },
};

if (baselineVus > 0 && routes.length > 1) {
  scenarios.baseline_routes = {
    executor: "constant-vus",
    vus: baselineVus,
    duration,
    exec: "hitBaseline",
  };
}

export const options = {
  scenarios,
  discardResponseBodies: true,
};

function sendRequest(idx) {
  const route = routes[idx];
  let response;
  if ((route.method || "GET").toUpperCase() === "POST") {
    response = http.post(route.url, route.payload || "{}", {
      headers: { "Content-Type": "application/json" },
    });
  } else {
    response = http.get(route.url);
  }
  routeCounters[idx].add(1);
  check(response, { "status is 200": (item) => item.status === 200 });
}

export function hitTarget() {
  sendRequest(targetIdx);
}

export default function () {
  hitTarget();
}

export function hitBaseline() {
  const others = [];
  for (let index = 0; index < routes.length; index += 1) {
    if (index !== targetIdx) others.push(index);
  }
  if (others.length === 0) return;
  const selected = others[(__ITER + __VU) % others.length];
  sendRequest(selected);
}
