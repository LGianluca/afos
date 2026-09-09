import assert from "node:assert/strict";
import { attemptTimeoutMs, BROWSER_ATTEMPT_TIMEOUT_MS, browserAttemptTimeoutMs } from "../src/lib/api/attemptTimeout.ts";

assert.equal(attemptTimeoutMs(undefined), 65_000);
assert.equal(attemptTimeoutMs("140"), 140_000);
assert.ok(attemptTimeoutMs("140") < BROWSER_ATTEMPT_TIMEOUT_MS);
assert.equal(BROWSER_ATTEMPT_TIMEOUT_MS, 150_000);
assert.equal(browserAttemptTimeoutMs("conversation"), 150_000);
assert.equal(browserAttemptTimeoutMs("opportunity_research"), 380_000);
assert.equal(attemptTimeoutMs("370", true), 370_000);
assert.equal(attemptTimeoutMs(undefined, true), 65_000);
assert.throws(() => attemptTimeoutMs("370"));
assert.throws(() => attemptTimeoutMs("371", true));
for (const value of ["", "0", "64", "141", "Infinity", "140.5", " 140", "1e2"]) {
  assert.throws(() => attemptTimeoutMs(value));
}
console.log("Attempt transport timeout configuration passed; no network calls.");
