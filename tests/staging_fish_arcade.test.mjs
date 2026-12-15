import test from "node:test";
import assert from "node:assert/strict";
import {
  normalizeFishList,
  applyWorldEvent,
  clampShotAmount,
} from "../staging_fish_arcade.js";

test("normalizes authoritative fish snapshots", () => {
  const fish = normalizeFishList([{
    fish_id: "fish-1", x: 0.2, y: 0.4, vx: 0.1, vy: -0.1, radius: 0.04, reward: 10,
  }]);
  assert.equal(fish.length, 1);
  assert.equal(fish[0].fish_id, "fish-1");
});

test("rejects malformed or oversized fish snapshots", () => {
  assert.throws(() => normalizeFishList({}), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{
    fish_id: "x", x: 1.2, y: 0, vx: 0, vy: 0, radius: 0.1, reward: 1,
  }]), /invalid_world_fish/);
});

test("applies authoritative movement ticks to local interpolation", () => {
  const fish = new Map([["fish-1", {
    fish_id: "fish-1", x: 0.95, y: 0.2, vx: 0.1, vy: -0.1, radius: 0.05, reward: 5,
  }]]);
  applyWorldEvent(fish, { type: "fish_moved", payload: { dt: 1 } });
  assert.ok(Math.abs(fish.get("fish-1").x - 0.05) < 1e-9);
  assert.ok(Math.abs(fish.get("fish-1").y - 0.1) < 1e-9);
});

test("removes fish only when a server event names the fish", () => {
  const fish = new Map([["fish-1", { fish_id: "fish-1" }]]);
  applyWorldEvent(fish, { type: "shot_resolved", payload: { fish_id: "fish-1" } });
  assert.equal(fish.size, 0);
});

test("clamps the shot slider to the supported virtual coin range", () => {
  assert.equal(clampShotAmount("0"), 1);
  assert.equal(clampShotAmount("50"), 50);
  assert.equal(clampShotAmount("75"), 50);
  assert.throws(() => clampShotAmount("2.5"), /invalid_shot_amount/);
});
