import test from "node:test";
import assert from "node:assert/strict";
import { headline } from "../src/beat-model.js";

test("City Beat describes records and rankings without inferring why they changed", () => {
  assert.equal(headline({ kind: "rank", rank: 7, name: "A Co" }), "A Co enters the top ten at #7");
  assert.equal(headline({ kind: "gap", name: "A Co" }), "A Co · Four months without a recorded payment");
});
