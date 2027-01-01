import { test } from "node:test";
import assert from "node:assert/strict";
import { ahead, also, choose, companySide, mist, question, span, usefulness, words } from "./choose.js";

const now = "2027-01-01T20:00:00Z";
const cut = (id, minutes, chances, more = {}) =>
  ({ id, district: id, started: new Date(Date.parse(now) - minutes * 60e3).toISOString(), chances, ...more });

test("the saved area comes first, even when we have no answer for it", () => {
  const got = choose([cut("A1", 90, { 3: 80, 4: 75, 6: 20 }), cut("B2", 10, { 3: 50, 4: 41, 6: 32 })], now, "B2");
  assert.equal(got.cut.id, "B2"); assert.equal(got.why, "yours"); assert.deepEqual(got.live.map((c) => c.id), ["A1"]);
});
test("otherwise the most useful answer, not the newest cut", () => {
  const got = choose([cut("NEW", 5, { 3: 50, 4: 45, 6: 31 }), cut("SIX", 100, { 3: 60, 4: 55, 6: 2 }), cut("FOUR", 120, { 3: 60, 4: 71, 6: 40 })], now);
  assert.equal(got.cut.id, "FOUR"); assert.equal(got.why, "answer");
});
test("with no answer for any open cut, the replay leads and the live ones are listed", () => {
  const got = choose([cut("A", 5, { 3: 50, 4: 45, 6: 31 }), cut("B", 9, {})], now);
  assert.equal(got.cut, null); assert.equal(got.why, "replay"); assert.equal(got.live.length, 2);
  assert.equal(choose([], now).why, "replay");
});
test("an answer about another line than the one asked ranks last, and is still said", () => {
  const six = cut("SIX", 60, { 3: 60, 4: 55, 6: 2 }), three = cut("THREE", 60, { 3: 71, 4: 55, 6: 40 });
  assert.equal(question(six, now), 3); assert.equal(also(six, now), 6); assert.equal(also(three, now), null);
  assert.equal(choose([six, three], now).cut.id, "THREE"); assert.equal(choose([six], now).cut.id, "SIX");
});
test("a sure answer about a line already passed isn't useful", () => {
  assert.equal(usefulness(cut("A", 250, { 4: 99, 6: 55 }), now), 0);
});
test("it asks about 4 hours wherever we have an answer for it, and otherwise the next line", () => {
  assert.equal(question(cut("A", 60, { 3: 90, 4: 75, 6: 40 }), now), 4);
  assert.equal(question(cut("A", 60, { 3: 90, 4: 60, 6: 40 }), now), 3);
  assert.equal(question(cut("A", 200, { 4: 60, 6: 90 }), now), 4);
  assert.equal(question(cut("A", 250, { 6: 60 }), now), 6);
  assert.equal(question(cut("A", 370, {}), now), null);
  assert.deepEqual(ahead(cut("A", 180, {}), now), [4, 6]);
});
test("nothing stronger than the two unsure answers below 70%", () => {
  for (let p = 31; p < 70; p++) {
    assert.equal(words(p, 4, 30 * 60e3), "Too early to say");
    assert.equal(words(p, 4, 90 * 60e3), "Could go either way");
  }
  assert.equal(words(70, 4, 0), "Likely to last past 4 hours");
  assert.equal(words(30, 6, 0), "Likely back within 6 hours");
  assert.equal(words(null, 3, 0), "No answer yet");
});
test("mist is doubt and nothing else", () => {
  assert.equal(mist(50, false), 1); assert.ok(mist(99, false) > 0); assert.equal(mist(20, false), mist(80, false)); assert.equal(mist(50, true), 0);
});
test("the company's ticket takes its side from the time it published", () => {
  const c = cut("A", 60, {}, { estimate: new Date(Date.parse(now) - 60 * 60e3 + 4.5 * 3600e3).toISOString() });
  assert.deepEqual([3, 4, 6].map((h) => companySide(c, h)), ["longer", "longer", "within"]);
  assert.equal(companySide(cut("A", 60, {}), 3), null);
});
test("times are said plainly", () => { assert.equal(span(263 * 60e3), "4 h 23 min"); assert.equal(span(40 * 60e3), "40 min"); assert.equal(span(7200e3), "2 h"); });
