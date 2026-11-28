import http from "k6/http";
import { check } from "k6";

const targetUrl = __ENV.TARGET_URL;
const method = (__ENV.HTTP_METHOD || "GET").toUpperCase();
const defaultPayload = targetUrl.endsWith("/user-normalize")
  ? '{"username":"cloudforge","role":"viewer"}'
  : '{"message":"cloudforge","count":3}';
const payloadJson = __ENV.PAYLOAD_JSON || defaultPayload;
const vus = Number(__ENV.K6_VUS || 4);
const duration = __ENV.K6_DURATION || "10s";

export const options = {
  vus: vus,
  duration: duration,
  discardResponseBodies: true,
};

export default function () {
  let res;
  if (method === "POST") {
    res = http.post(targetUrl, payloadJson, {
      headers: { "Content-Type": "application/json" },
    });
  } else {
    res = http.get(targetUrl);
  }
  check(res, {
    "status is 200": (r) => r.status === 200,
  });
}
