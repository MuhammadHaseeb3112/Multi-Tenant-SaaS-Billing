// k6 load test for SaaS Billing: login, the main list pages, one write.
//
//   k6 run --no-usage-report -e BASE_URL=http://localhost:8080 -e VUS=50 loadtest/k6-load.js
//
// Each virtual user logs in once (as a demo account), then loops over what
// a real user does: invoices page (list + summary cards), dashboard
// (analytics, subscription, recent activity), team page, and every 10th
// iteration creates a draft invoice.
//
// Run it against a copy of the app, NOT the live site: auth endpoints are
// rate limited per IP (5 logins/min), so for the test the copy is started
// with THROTTLE_LOGIN_RATE / THROTTLE_LOGIN_EMAIL_RATE raised (see
// loadtest/README.md).

import http from "k6/http";
import { check, group, sleep } from "k6";
import { Trend } from "k6/metrics";

const BASE = __ENV.BASE_URL || "http://localhost:8080";
const VUS = Number(__ENV.VUS || 50);
const PASSWORD = __ENV.DEMO_PASSWORD || "DemoPass123!";
const ACCOUNTS = ["owner@demo.com", "accountant@demo.com"];

// Per-endpoint latency, so the slowest one stands out in the summary.
const endpoints = {};
for (const name of [
  "login", "me", "invoices", "invoice_summary", "analytics_overview",
  "subscription", "audit", "members", "create_invoice",
]) {
  endpoints[name] = new Trend(`ep_${name}`, true);
}

export const options = {
  scenarios: {
    users: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: __ENV.RAMP || "20s", target: VUS },
        { duration: __ENV.HOLD || "60s", target: VUS },
        { duration: "10s", target: 0 },
      ],
      gracefulRampDown: "10s",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<800"],
  },
  summaryTrendStats: ["avg", "med", "p(90)", "p(95)", "max"],
};

let session = null; // per VU: { headers, orgId }

function timed(name, response) {
  endpoints[name].add(response.timings.duration);
  return response;
}

function login() {
  const email = ACCOUNTS[__VU % ACCOUNTS.length];
  const res = timed(
    "login",
    http.post(
      `${BASE}/api/auth/login/`,
      JSON.stringify({ email, password: PASSWORD }),
      {
        headers: { "Content-Type": "application/json", Origin: BASE },
        tags: { name: "login" },
      },
    ),
  );
  check(res, { "login 200": (r) => r.status === 200 });
  if (res.status !== 200) {
    return null;
  }

  const headers = {
    Authorization: `Bearer ${res.json("tokens.access")}`,
    "Content-Type": "application/json",
  };
  const me = timed(
    "me",
    http.get(`${BASE}/api/auth/me/`, { headers, tags: { name: "me" } }),
  );
  const orgs = me.json("organizations") || [];
  const acme = orgs.find((org) => org.slug === "acme-analytics-demo") || orgs[0];
  return acme ? { headers, orgId: acme.id, role: acme.role } : null;
}

function get(name, path) {
  const res = timed(
    name,
    http.get(`${BASE}${path}`, { headers: session.headers, tags: { name } }),
  );
  check(res, { [`${name} 200`]: (r) => r.status === 200 });
  return res;
}

export default function () {
  if (!session) {
    session = login();
    if (!session) {
      sleep(1);
      return;
    }
  }

  const org = session.orgId;

  group("invoices page", () => {
    get("invoices", `/api/invoices/organizations/${org}/?page=1&page_size=20&source=customers`);
    get("invoice_summary", `/api/invoices/organizations/${org}/summary/?source=customers`);
  });

  group("dashboard", () => {
    get("analytics_overview", `/api/analytics/organizations/${org}/overview/`);
    get("subscription", `/api/billing/organizations/${org}/subscription/`);
    get("audit", `/api/audit/organizations/${org}/?limit=10`);
  });

  // The team page is for owners and admins only.
  if (session.role === "OWNER" || session.role === "ADMIN") {
    group("team page", () => {
      get("members", `/api/organizations/${org}/members/`);
    });
  }

  // One write: a draft invoice (no email, no Stripe).
  if (__ITER % 10 === 0) {
    const today = new Date().toISOString().slice(0, 10);
    const res = timed(
      "create_invoice",
      http.post(
        `${BASE}/api/invoices/organizations/${org}/`,
        JSON.stringify({
          issue_date: today,
          due_date: today,
          currency: "USD",
          tax: "0.00",
          billing_email: `load+${__VU}@example.com`,
          send_now: false,
          items: [{ description: "Load test", quantity: 1, unit_price: "10.00" }],
        }),
        { headers: session.headers, tags: { name: "create_invoice" } },
      ),
    );
    check(res, { "create_invoice 201": (r) => r.status === 201 });
  }

  // Think time: a person reads the page before clicking again.
  sleep(1 + Math.random());
}
