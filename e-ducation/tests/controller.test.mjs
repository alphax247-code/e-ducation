import assert from "node:assert/strict";
import { createController } from "../static/js/rtc/controller.js";

const good = { loss: 0.005, rtt: 120, available: 2000 };
const run = (c, sample, n) => { for (let i = 0; i < n; i++) c.feed(sample); return c.tier; };

// Starts cautious, climbs one step at a time on a clean line.
let c = createController({ start: 2 });
assert.equal(run(c, good, 3), 3);
assert.equal(run(c, good, 3), 4);

// Heavy loss drops two steps at once; sound-only is the floor.
c = createController({ start: 4 });
assert.equal(run(c, { loss: 0.4, rtt: 300 }, 1), 2);
assert.equal(run(c, { loss: 0.4, rtt: 300 }, 1), 0);
assert.equal(run(c, { loss: 0.4, rtt: 300 }, 5), 0);

// Mild trouble must persist before it costs a step.
c = createController({ start: 4 });
assert.equal(run(c, { loss: 0.12, rtt: 200 }, 1), 4);
assert.equal(run(c, { loss: 0.12, rtt: 200 }, 1), 3);

// A path that cannot carry the tier's bitrate falls even with low loss.
c = createController({ start: 3 });
assert.ok(run(c, { loss: 0, rtt: 200, available: 60 }, 2) < 3);

// A failed climb makes the next climb slower (no flapping).
c = createController({ start: 2 });
run(c, good, 3); assert.equal(c.tier, 3);
run(c, { loss: 0.12, rtt: 200 }, 2); assert.equal(c.tier, 2);
assert.equal(run(c, good, 3), 2, "should wait longer after a failed climb");
assert.equal(run(c, good, 4), 3);

// The user's ceiling is respected and applied at once.
c = createController({ start: 4 });
assert.equal(c.setCeiling(1), 1);
assert.equal(run(c, good, 50), 1);

// Marginal conditions hold steady instead of oscillating.
c = createController({ start: 3 });
const marginal = { loss: 0.05, rtt: 600, available: 500 };
assert.equal(run(c, marginal, 100), 3);
console.log("controller ok");
