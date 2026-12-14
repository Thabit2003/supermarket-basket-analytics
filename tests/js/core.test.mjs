// Tests for the parts of web/core.js that do not need a real browser page.
// Run them with:  node --test tests/js
//
// core.js builds two empty page elements when it loads, so these tests give it a very small
// stand-in for `document` first. The functions tested here only work on numbers, text and
// requests, so the stand-in never has to behave like a real page.

import test from "node:test";
import assert from "node:assert/strict";

function fakeNode(tag) {
  return { tag, children: [], style: {}, className: "", textContent: "",
           appendChild(child) { this.children.push(child); return child; },
           setAttribute() {}, addEventListener() {} };
}
globalThis.document = { body: fakeNode("body"), createElement: fakeNode, createElementNS: (ns, tag) => fakeNode(tag) };
globalThis.window = { innerWidth: 1000, innerHeight: 800 };

const core = await import("../../web/core.js");

// ------------------------------------------------------------------ number formatting
test("fmt groups thousands and trims to the requested digits", () => {
  assert.equal(core.fmt(14963), "14,963");
  assert.equal(core.fmt(3.14159), "3.14");
  assert.equal(core.fmt(3.14159, 3), "3.142");
  assert.equal(core.fmt(2, 2), "2");
});

test("fmt leaves text alone and shows nothing for a missing value", () => {
  assert.equal(core.fmt("whole milk"), "whole milk");
  assert.equal(core.fmt(null), "");
  assert.equal(core.fmt(undefined), "");
});

// ------------------------------------------------------------------ axis maths
test("niceStep rounds to 1, 2, 5 or 10 times a power of ten", () => {
  assert.equal(core.niceStep(0.8), 1);
  assert.equal(core.niceStep(1.7), 2);
  assert.equal(core.niceStep(4), 5);
  assert.equal(core.niceStep(7), 10);
  assert.equal(core.niceStep(130), 200);
});

test("niceRange covers the data with round tick values", () => {
  const { lo, hi, step } = core.niceRange(3, 97, 5);
  assert.equal(step, 20);
  assert.equal(lo, 0);
  assert.equal(hi, 100);
});

test("niceRange copes with a flat series", () => {
  const { lo, hi } = core.niceRange(5, 5, 4);
  assert.ok(lo <= 5 && hi > 5);
});

// ------------------------------------------------------------------ building request URLs
function fakeFetch(answer = { ok: true, body: {} }) {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return { ok: answer.ok, json: async () => { if (answer.unreadable) throw new Error("not json"); return answer.body; } };
  };
  return calls;
}

test("api builds a query string and skips empty values", async () => {
  const calls = fakeFetch();
  await core.api("/api/pairs", { n: 10, by: "lift", start: "", end: undefined, item: null, min_together: 0 });
  assert.equal(calls[0].url, "/api/pairs?n=10&by=lift&min_together=0");   // 0 is a real value, "" and null are not
});

test("api adds no question mark when there are no parameters", async () => {
  const calls = fakeFetch();
  await core.api("/api/overview");
  assert.equal(calls[0].url, "/api/overview");
});

test("api encodes spaces and symbols in item names", async () => {
  const calls = fakeFetch();
  await core.api("/api/recommend", { item: "fruit & veg/juice" });
  assert.equal(calls[0].url, "/api/recommend?item=fruit+%26+veg%2Fjuice");
});

test("post sends JSON with the secret token from the session", async () => {
  const calls = fakeFetch();
  core.state.session.token = "abc123";
  await core.post("/api/baskets", { member: 1, items: ["tea"] });
  const { options } = calls[0];
  assert.equal(options.method, "POST");
  assert.equal(options.headers["X-CSRF-Token"], "abc123");
  assert.equal(options.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(options.body), { member: 1, items: ["tea"] });
});

// ------------------------------------------------------------------ reading the server's answer
test("a failed request shows the server's own message", async () => {
  fakeFetch({ ok: false, body: { error: "unicorn is not in the graph." } });
  await assert.rejects(core.api("/api/recommend", { item: "unicorn" }), { message: "unicorn is not in the graph." });
});

test("a failed request without a message gets a plain default", async () => {
  fakeFetch({ ok: false, body: {} });
  await assert.rejects(core.api("/api/overview"), { message: "The request failed." });
});

test("an answer that is not JSON is reported, not crashed on", async () => {
  fakeFetch({ ok: true, unreadable: true });
  await assert.rejects(core.api("/api/overview"), { message: "The server sent an unreadable answer." });
});

// ------------------------------------------------------------------ small helpers
test("debounce runs once, after the quiet period, with the last arguments", async () => {
  const seen = [];
  const run = core.debounce((value) => seen.push(value), 20);
  run(1); run(2); run(3);
  assert.deepEqual(seen, []);
  await new Promise((resolve) => setTimeout(resolve, 60));
  assert.deepEqual(seen, [3]);
});

test("uid gives a different name each time, with the prefix", () => {
  const a = core.uid("chart-"), b = core.uid("chart-");
  assert.notEqual(a, b);
  assert.ok(a.startsWith("chart-") && b.startsWith("chart-"));
});

test("el puts text in as text, never as HTML", () => {
  const node = core.el("div", "<img src=x onerror=alert(1)>", "note");
  assert.equal(node.textContent, "<img src=x onerror=alert(1)>");
  assert.equal(node.className, "note");
});

test("clear removes every child", () => {
  const box = { firstChild: 1, removeChild() { this.firstChild = this.firstChild < 3 ? this.firstChild + 1 : null; } };
  assert.equal(core.clear(box), box);
  assert.equal(box.firstChild, null);
});
