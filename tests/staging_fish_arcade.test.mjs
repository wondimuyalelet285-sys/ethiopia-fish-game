import test from "node:test";
import assert from "node:assert/strict";
import {
  normalizeFishList,
  underwaterLightRayMotion,
  seabedSparkleMotion,
  createArcadeSoundController,
  isSafeStagingEndpoints,
  applyWorldEvent,
  clampShotAmount,
  sharkFinSway,
  sharkLungeMotion,
  sharkThreatPulse,
  scorpionClawSnap,
  scorpionPounceMotion,
  scorpionStingerSwing,
  sharkJawOpen,
  entityAppearance,
  shotResultMessage,
  shotErrorMessage,
  balanceErrorMessage,
  worldEventErrorMessage,
  balanceRetryDelay,
  shouldRefreshBalanceOnConnection,
  createShotFeedbackEffect,
  createWorldShotFeedback,
  cannonRecoil,
  smoothCannonAngle,
  cannonMuzzleFlash,
  impactShakeOffset,
  impactParticlePosition,
  rewardCoinPosition,
  impactBurstMotion,
  impactWaterRipple,
  impactColorForEntity,
  bombExplosionMotion,
  entityDespawnMotion,
  entitySpawnMotion,
  rewardPopupMotion,
  coinCounterValue,
  projectileMuzzleOrigin,
  projectilePoint,
  projectileGlowMotion,
  projectileCometMotion,
  projectileTravelDuration,
  fishVisualOffset,
  fishHorizontalOffset,
  fishCurrentDrift,
  fishSchoolMotion,
  fishSchoolHeading,
  smoothFishHeading,
  fishTurnBank,
  fishSpeciesSwimMotion,
  fishDartMotion,
  fishDartLean,
  fishScaleShimmer,
  fishTailSwing,
  fishEyeOpenness,
  fishFinFlutter,
  fishGillPulse,
  fishWakeMotion,
  fishMouthOpenness,
  fishBreathBubble,
  fishBodyBob,
  fishBodyFlex,
  fishColorPalette,
  fishMarkingStyle,
  fishBodyProfile,
  fishVisualScale,
  entityVisualScale,
  fishDepthProfile,
  fishShadowProfile,
  fishFacingAngle,
  fishSwimSway,
  findAimTarget,
  assistedAimPoint,
  lockedAimPoint,
  fishDisplayPosition,
  hazardMotion,
  fishRenderPositions,
  aimReticleRadius,
  shouldRenderFrame,
  ambientBubblePosition,
  ambientPlanktonPosition,
  waterCausticPatch,
  waterLightBloomMotion,
  reefAnemoneMotion,
  reefBranchMotion,
  goldenFishAura,
} from "../staging_fish_arcade.js";


test("scales soft underwater shadows with fish depth", () => {
  const far = fishShadowProfile(40, 0.1);
  const near = fishShadowProfile(40, 0.9);
  assert.ok(near.radiusX > far.radiusX);
  assert.ok(near.alpha > far.alpha);
  assert.ok(near.y > far.y);
  assert.ok(near.blur > far.blur);
  assert.ok(near.offsetY > far.offsetY);
  assert.equal(fishShadowProfile(40, -1).alpha, fishShadowProfile(40, 0).alpha);
  assert.throws(() => fishShadowProfile(0, 0.5), /invalid_fish_shadow_profile/);
});

test("banks small fish into their brief dart turns", () => {
  assert.ok(fishDartLean({ x: 2.4, y: 0, intensity: 1 }) > 0);
  assert.ok(fishDartLean({ x: -2.4, y: 0, intensity: 1 }) < 0);
  assert.equal(fishDartLean({ x: 0, y: 0, intensity: 0 }), 0);
  assert.ok(Math.abs(fishDartLean({ x: 8, y: 0, intensity: 1 })) <= 0.12);
  assert.throws(() => fishDartLean(null), /invalid_fish_dart_lean/);
  assert.throws(() => fishDartLean({ x: 1, y: 0, intensity: 2 }), /invalid_fish_dart_lean/);
});

test("adds brief size-sensitive individual fish dart bursts", () => {
  const tiny = fishDartMotion("dart-fish-a", 0.02, 0);
  const medium = fishDartMotion("dart-fish-a", 0.05, 0);
  const large = fishDartMotion("dart-fish-a", 0.09, 0);
  assert.deepEqual(tiny, fishDartMotion("dart-fish-a", 0.02, 0));
  assert.ok(Math.abs(tiny.x) >= Math.abs(medium.x));
  assert.ok(Math.abs(medium.x) >= Math.abs(large.x));
  assert.ok(Math.abs(tiny.x) <= 2.4);
  assert.ok(tiny.intensity >= medium.intensity);
  assert.ok(medium.intensity >= large.intensity);
  assert.ok(tiny.intensity >= 0 && tiny.intensity <= 1);
  assert.equal(large.active, false);
  assert.throws(() => fishDartMotion("", 0.02, 0), /invalid_fish_dart_motion/);
});

test("gives fish a stable depth scale, opacity, and draw-order key", () => {
  const far = fishDepthProfile("depth-fish-a", 0.1);
  const near = fishDepthProfile("depth-fish-a", 0.9);
  assert.deepEqual(far, fishDepthProfile("depth-fish-a", 0.1));
  assert.ok(near.scale > far.scale);
  assert.ok(near.alpha > far.alpha);
  assert.ok(near.sortKey > far.sortKey);
  assert.equal(fishDepthProfile("depth-fish-a", -2).depth, 0);
  assert.equal(fishDepthProfile("depth-fish-a", 2).depth, 1);
  assert.throws(() => fishDepthProfile("", 0.5), /invalid_fish_depth_profile/);
});

test("smooths fish turns along the shortest angular path", () => {
  const nearPositivePi = Math.PI - 0.08;
  const nearNegativePi = -Math.PI + 0.08;
  const halfway = smoothFishHeading(nearPositivePi, nearNegativePi, 0.5);
  assert.ok(Math.abs(halfway - Math.PI) < 0.001);
  assert.equal(smoothFishHeading(0, Math.PI / 2, 0), 0);
  assert.ok(Math.abs(smoothFishHeading(0, Math.PI / 2, 0.5) - Math.PI / 4) < 1e-12);
  assert.throws(() => smoothFishHeading(0, 1, 1.1), /invalid_fish_heading_smoothing/);
});

test("leans fish naturally into smooth heading turns", () => {
  assert.ok(fishTurnBank(0, 0.4) > 0);
  assert.ok(fishTurnBank(0, -0.4) < 0);
  assert.equal(fishTurnBank(1, 1), 0);
  assert.ok(Math.abs(fishTurnBank(0, Math.PI)) <= 0.16);
  const acrossWrap = fishTurnBank(Math.PI - 0.1, -Math.PI + 0.1);
  assert.ok(Math.abs(acrossWrap) < 0.1);
  assert.throws(() => fishTurnBank(NaN, 0), /invalid_fish_turn_bank/);
});

test("nearby same-species fish gently align their swim heading", () => {
  const fish = { fish_id: "heading-a", kind: "fish", x: 0.4, y: 0.5, vx: 0.04, vy: 0 };
  const peers = [
    fish,
    { fish_id: "heading-b", kind: "fish", x: 0.45, y: 0.5, vx: 0, vy: 0.04 },
    { fish_id: "heading-c", kind: "fish", x: 0.46, y: 0.51, vx: 0, vy: 0.04 },
    { fish_id: "shark", kind: "shark", x: 0.41, y: 0.5, vx: 0, vy: 0.1 },
  ];
  const angle = fishSchoolHeading(fish, peers);
  assert.ok(angle > 0 && angle < 0.22);
  assert.equal(fishSchoolHeading(fish, [fish]), 0);
  assert.throws(() => fishSchoolHeading({ ...fish, vx: NaN }, peers), /invalid_fish_school_heading/);
});

test("dense fish shoals follow only their six nearest neighbours deterministically", () => {
  const lead = { fish_id: "school-lead", kind: "fish", x: 0.5, y: 0.5 };
  const peers = Array.from({ length: 10 }, (_, index) => ({
    fish_id: `shoal-${index}`,
    kind: "fish",
    x: 0.505 + index * 0.006,
    y: 0.5 + (index % 2) * 0.004,
  }));
  const motion = fishSchoolMotion(lead, [lead, ...peers], 120);
  assert.equal(motion.count, 6);
  assert.deepEqual(motion, fishSchoolMotion(lead, [lead, ...peers].reverse(), 120));
  assert.ok(Math.abs(motion.x) <= 2.85);
  assert.ok(Math.abs(motion.y) <= 2.75);
});

test("fish shoals briefly disperse and smoothly regroup on a deterministic cycle", () => {
  const fish = { fish_id: "shoal-pulse-a", kind: "fish", x: 0.5, y: 0.5 };
  const peer = { fish_id: "shoal-pulse-b", kind: "fish", x: 0.54, y: 0.5 };
  const frames = Array.from({ length: 420 }, (_, frame) =>
    fishSchoolMotion(fish, [fish, peer], frame));
  assert.ok(frames.some((motion) => motion.dispersion > 0.9));
  assert.ok(frames.some((motion) => motion.dispersion === 0));
  assert.ok(frames.every((motion) =>
    motion.dispersion >= 0 && motion.dispersion <= 1 &&
    Math.abs(motion.x) <= 2.85 && Math.abs(motion.y) <= 2.75));
  assert.deepEqual(frames[180], fishSchoolMotion(fish, [fish, peer], 180));
});

test("nearby fish of the same type gently swim as a school", () => {
  const lead = { fish_id: "school-a", kind: "fish", x: 0.4, y: 0.5 };
  const peers = [
    lead,
    { fish_id: "school-b", kind: "fish", x: 0.48, y: 0.52 },
    { fish_id: "school-c", kind: "fish", x: 0.44, y: 0.46 },
    { fish_id: "shark-a", kind: "shark", x: 0.41, y: 0.5 },
    { fish_id: "far-a", kind: "fish", x: 0.9, y: 0.9 },
  ];
  const first = fishSchoolMotion(lead, peers, 100);
  assert.deepEqual(first, fishSchoolMotion(lead, peers, 100));
  assert.equal(first.count, 2);
  assert.ok(Math.abs(first.x) <= 2.85);
  assert.ok(Math.abs(first.y) <= 2.75);
  assert.equal(first.separated, 1);
  assert.deepEqual(fishSchoolMotion(lead, [lead], 100), { x: 0, y: 0, count: 0 });
  assert.throws(() => fishSchoolMotion(null, peers, 0), /invalid_fish_school_motion/);
  assert.throws(() => fishSchoolMotion(lead, peers, -1), /invalid_fish_school_motion/);
});

test("individual fish current drift is subtle and deterministic", () => {
  const first = fishCurrentDrift("current-fish-1", 120);
  assert.deepEqual(first, fishCurrentDrift("current-fish-1", 120));
  assert.notDeepEqual(first, fishCurrentDrift("current-fish-1", 180));
  assert.notDeepEqual(first, fishCurrentDrift("current-fish-2", 120));
  assert.ok(Math.abs(first.x) <= 1.2);
  assert.ok(Math.abs(first.y) <= 1.5);
  assert.throws(() => fishCurrentDrift("", 0), /invalid_fish_animation/);
  assert.throws(() => fishCurrentDrift("current-fish-1", -1), /invalid_fish_animation/);
});

test("adds soft underwater light blooms with bounded deterministic motion", () => {
  const first = waterLightBloomMotion(2, 40, 800, 500);
  assert.deepEqual(first, waterLightBloomMotion(2, 40, 800, 500));
  assert.notDeepEqual(first, waterLightBloomMotion(2, 100, 800, 500));
  assert.ok(first.x >= 0 && first.x <= 800);
  assert.ok(first.y >= 0 && first.y <= 500);
  assert.ok(first.radius > 0);
  assert.ok(first.alpha >= 0.025 && first.alpha <= 0.05);
  assert.throws(() => waterLightBloomMotion(4, 0, 800, 500), /invalid_water_light_bloom/);
  assert.throws(() => waterLightBloomMotion(0, -1, 800, 500), /invalid_water_light_bloom/);
  assert.throws(() => waterLightBloomMotion(0, 0, 0, 500), /invalid_water_light_bloom/);
});

test("underwater caustic light patches drift and shimmer deterministically", () => {
  const first = waterCausticPatch(4, 120, 360, 640);
  assert.deepEqual(first, waterCausticPatch(4, 120, 360, 640));
  assert.notDeepEqual(first, waterCausticPatch(4, 180, 360, 640));
  assert.ok(first.radiusX > first.radiusY);
  assert.ok(first.alpha >= 0.07 && first.alpha <= 0.16);
  assert.ok(Number.isFinite(first.rotation));
  assert.throws(() => waterCausticPatch(-1, 0, 360, 640), /invalid_water_caustic/);
  assert.throws(() => waterCausticPatch(10, 0, 360, 640), /invalid_water_caustic/);
  assert.throws(() => waterCausticPatch(0, -1, 360, 640), /invalid_water_caustic/);
  assert.throws(() => waterCausticPatch(0, 0, 0, 640), /invalid_water_caustic/);
});

test("fish breathing bubbles animate deterministically and fade naturally", () => {
  const first = fishBreathBubble("fish-bubble-a", 20, 40);
  assert.deepEqual(first, fishBreathBubble("fish-bubble-a", 20, 40));
  assert.notDeepEqual(first, fishBreathBubble("fish-bubble-a", 55, 40));
  assert.ok(first.radius > 0);
  assert.ok(first.alpha >= 0 && first.alpha <= 0.58);
  assert.ok(Number.isFinite(first.x) && Number.isFinite(first.y));
  assert.throws(() => fishBreathBubble("", 0, 40), /invalid_fish_animation/);
  assert.throws(() => fishBreathBubble("fish-bubble-a", -1, 40), /invalid_fish_animation/);
  assert.throws(() => fishBreathBubble("fish-bubble-a", 1, 0), /invalid_fish_animation/);
});

test("small, medium, and large fish have distinct swimming rhythms", () => {
  const small = fishSpeciesSwimMotion("swim-1", "fish", 0.025, 20);
  const medium = fishSpeciesSwimMotion("swim-1", "fish", 0.05, 20);
  const large = fishSpeciesSwimMotion("swim-1", "fish", 0.09, 20);
  assert.equal(small.size, "small");
  assert.equal(medium.size, "medium");
  assert.equal(large.size, "large");
  assert.ok(Math.abs(small.x) <= 2.8);
  assert.ok(Math.abs(medium.x) <= 2);
  assert.ok(Math.abs(large.x) <= 1.35);
  assert.deepEqual(
    fishSpeciesSwimMotion("swim-1", "fish", 0.025, 20),
    fishSpeciesSwimMotion("swim-1", "fish", 0.025, 20),
  );
  assert.throws(() => fishSpeciesSwimMotion("", "fish", 0.05, 1), /invalid_fish_species_motion/);
  const golden = fishSpeciesSwimMotion("golden-1", "golden_fish", 0.06, 20);
  assert.equal(golden.size, "golden");
  assert.ok(golden.shimmer >= 0 && golden.shimmer <= 1);
  assert.notDeepEqual(
    fishSpeciesSwimMotion("golden-1", "golden_fish", 0.06, 20),
    fishSpeciesSwimMotion("golden-1", "fish", 0.06, 20),
  );
  assert.throws(() => fishSpeciesSwimMotion("x", "shark", 0.05, 1), /invalid_fish_species_motion/);
});

test("fish body profiles provide distinct deterministic arcade silhouettes", () => {
  const ids = ["species-0", "species-1", "species-2", "species-3", "species-4"];
  const profiles = ids.map(id => fishBodyProfile(id));
  assert.ok(profiles.every(profile =>
    ["oval", "slender", "deep", "diamond", "round"].includes(profile.bodyShape)));
  assert.equal(new Set(profiles.map(profile => profile.bodyShape)).size, 5);
  assert.deepEqual(fishBodyProfile("species-0"), fishBodyProfile("species-0"));
  assert.equal(fishBodyProfile("species-0", "golden_fish").bodyShape, profiles[0].bodyShape);
});

test("plays optional arcade shot and hit sounds only while enabled", () => {
  const played = [];
  const sound = createArcadeSoundController({ playTone: (kind) => played.push(kind) });
  assert.equal(sound.isEnabled(), true);
  sound.playShot();
  sound.playHit();
  assert.deepEqual(played, ["shot", "hit"]);
  assert.equal(sound.setEnabled(false), false);
  sound.playShot();
  sound.playHit();
  assert.deepEqual(played, ["shot", "hit"]);
  assert.equal(sound.isEnabled(), false);
  assert.equal(sound.setEnabled(true), true);
  sound.playShot();
  assert.deepEqual(played, ["shot", "hit", "shot"]);
  sound.close();
  sound.playHit();
  assert.equal(sound.isEnabled(), false);
  assert.deepEqual(played, ["shot", "hit", "shot"]);
  assert.throws(() => sound.setEnabled("yes"), /invalid_arcade_sound_state/);
});

test("keeps audio failures from interrupting arcade gameplay", () => {
  const sound = createArcadeSoundController({
    playTone() { throw new Error("audio unavailable"); },
  });
  assert.doesNotThrow(() => sound.playShot());
  assert.doesNotThrow(() => sound.playHit());
  assert.equal(sound.isEnabled(), true);
  assert.throws(() => createArcadeSoundController({ playTone: null }), /invalid_arcade_sound_controller/);
});

test("accepts only secure staging API endpoints and rejects the live Render host", () => {
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/api/shoot",
    "wss://staging-gateway.example.com/ws/world",
  ), true);
  assert.equal(isSafeStagingEndpoints(
    "http://staging-shot.example.com/api/shoot",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://ethiopia-fish-game.onrender.com/api/shoot",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://preview.ethiopia-fish-game.onrender.com/api/shoot",
    "wss://staging.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging.example.com/api/shoot",
    "wss://preview.ethiopia-fish-game.onrender.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://ethiopia-fish-game.onrender.com./api/shoot",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/api/shoot",
    "wss://ethiopia-fish-game.onrender.com./ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/api/shoot?token=bad",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/wrong",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://user:secret@staging-shot.example.com/api/shoot",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/api/shoot",
    "wss://user:secret@staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/api/shoot#fragment",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "https://staging-shot.example.com/api/shoot",
    "wss://staging-gateway.example.com/ws/world?token=bad",
  ), false);
  assert.equal(isSafeStagingEndpoints(
    "not-a-url",
    "wss://staging-gateway.example.com/ws/world",
  ), false);
});

test("assigns distinct illustrated fish species and fin silhouettes", () => {
  const species = new Set();
  const finStyles = new Set();
  for (let index = 0; index < 80; index += 1) {
    const profile = fishBodyProfile(`species-fish-${index}`);
    species.add(profile.species);
    finStyles.add(profile.dorsalStyle);
  }
  assert.deepEqual([...species].sort(),
    ["angelfish", "butterflyfish", "puffer", "reef", "tuna"]);
  assert.ok(finStyles.has("sail"));
  assert.ok(finStyles.has("spiny"));
  assert.ok(finStyles.has("twin"));
  const golden = fishBodyProfile("golden-species", "golden_fish");
  assert.ok(golden.species);
  assert.ok(golden.dorsalStyle);
});

test("normalizes authoritative fish snapshots", () => {
  const fish = normalizeFishList([{
    fish_id: "fish-1", x: 0.2, y: 0.4, vx: 0.1, vy: -0.1, radius: 0.04, reward: 10,
  }]);
  assert.equal(fish.length, 1);
  assert.equal(fish[0].fish_id, "fish-1");
  assert.equal(fish[0].kind, "fish");
});

test("accepts only server-defined arcade entity types", () => {
  const entities = ["fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"];
  for (const kind of entities) {
    const [item] = normalizeFishList([{
      fish_id: kind, kind, x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05,
      reward: kind === "fish" ? 1 : kind === "golden_fish" ? 80 : kind === "shark" ? 30 : kind === "scorpion" ? 120 : kind === "bomb" ? 780 : 0,
    }]);
    assert.equal(item.kind, kind);
    assert.equal(typeof entityAppearance(kind).isHazard, "boolean");
  }
  assert.equal(entityAppearance("shark").isHazard, true);
  assert.equal(entityAppearance("scorpion").isHazard, true);
  assert.equal(entityAppearance("strong_scorpion").isHazard, true);
  assert.equal(entityAppearance("bomb").isHazard, true);
  assert.equal(entityAppearance("golden_fish").isHazard, false);
  assert.throws(() => entityAppearance("unknown"), /invalid_entity_type/);
  assert.throws(() => normalizeFishList([{
    fish_id: "bad", kind: "unknown", x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05, reward: 1,
  }]), /invalid_world_fish/);
});

test("normalizes backend spawn entity_type and rejects conflicting type fields", () => {
  const [spawned] = normalizeFishList([{
    fish_id: "spawned-shark", entity_type: "shark",
    x: 0.5, y: 0.5, vx: 0.01, vy: 0, radius: 0.06, reward: 30,
  }]);
  assert.equal(spawned.kind, "shark");
  assert.equal(entityAppearance(spawned.kind).isHazard, true);
  assert.throws(() => normalizeFishList([{
    fish_id: "conflict", kind: "fish", entity_type: "bomb",
    x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05, reward: 1,
  }]), /invalid_world_fish/);
});

test("rejects entity rewards outside the authoritative arcade profile", () => {
  const base = { x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05 };
  for (const [kind, reward] of [
    ["fish", 0], ["fish", 1001], ["fish", 1.5],
    ["golden_fish", 79], ["golden_fish", 81],
    ["shark", 0], ["shark", 1], ["shark", 401],
    ["scorpion", 1], ["strong_scorpion", 1], ["bomb", 1],
  ]) {
    assert.throws(() => normalizeFishList([{
      ...base, fish_id: `bad-${kind}-${reward}`, kind, reward,
    }]), /invalid_world_fish_reward/);
  }
  assert.equal(normalizeFishList([{
    ...base, fish_id: "max-fish", kind: "fish", reward: 1000,
  }])[0].reward, 1000);
  assert.equal(normalizeFishList([{
    ...base, fish_id: "min-shark", kind: "shark", reward: 30,
  }])[0].reward, 30);
  assert.equal(normalizeFishList([{
    ...base, fish_id: "max-shark", kind: "shark", reward: 400,
  }])[0].reward, 400);
});

test("bounds authoritative fish identifiers and movement velocities", () => {
  const base = {
    fish_id: "bounded-fish", x: 0.5, y: 0.5, vx: 0.06, vy: -0.04, radius: 0.05, reward: 1,
  };
  assert.equal(normalizeFishList([base])[0].fish_id, "bounded-fish");
  assert.throws(() => normalizeFishList([{ ...base, fish_id: "x".repeat(65) }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{ ...base, fish_id: "x".repeat(129) }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{ ...base, vx: Number.MAX_VALUE }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{ ...base, vx: 0.1001 }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{ ...base, vy: -1.01 }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{ ...base, radius: 0.1001 }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{ ...base, injected: true }]), /invalid_world_fish/);
});

test("rejects malformed, oversized, or duplicate-ID fish snapshots", () => {
  assert.throws(() => normalizeFishList({}), /invalid_world_fish/);
  const overLimit = Array.from({ length: 25 }, (_, index) => ({
    fish_id: `fish-${index}`, x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05, reward: 1,
  }));
  assert.throws(() => normalizeFishList(overLimit), /invalid_world_fish/);
  const duplicate = {
    fish_id: "same-id", x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05, reward: 1,
  };
  assert.throws(() => normalizeFishList([duplicate, { ...duplicate }]), /invalid_world_fish/);
  assert.throws(() => normalizeFishList([{
    fish_id: "x", x: 1.2, y: 0, vx: 0, vy: 0, radius: 0.1, reward: 1,
  }]), /invalid_world_fish/);
});

test("applies authoritative movement ticks without teleporting fish across edges", () => {
  const fish = new Map([["fish-1", {
    fish_id: "fish-1", x: 0.95, y: 0.2, vx: 0.1, vy: -0.1, radius: 0.05, reward: 5,
  }]]);
  applyWorldEvent(fish, { type: "fish_moved", payload: { dt: 1, moved_fish: 1 } });
  assert.ok(Math.abs(fish.get("fish-1").x - 1.05) < 1e-9);
  assert.ok(Math.abs(fish.get("fish-1").y - 0.1) < 1e-9);
});

test("applies only valid authoritative shot resolutions", () => {
  const fish = new Map([["fish-1", {
    fish_id: "fish-1", kind: "fish", reward: 10,
  }]]);
  applyWorldEvent(fish, {
    type: "shot_resolved",
    payload: { hit: true, amount: 5, reward: 10, entity_type: "fish", fish_id: "fish-1" },
  });
  assert.equal(fish.size, 0);

  applyWorldEvent(fish, {
    type: "shot_resolved",
    payload: { hit: false, amount: 1, reward: 0, entity_type: null, fish_id: null },
  });
  assert.equal(fish.size, 0);
});

test("rejects shot events for missing or mismatched local fish", () => {
  const fish = new Map([["fish-1", {
    fish_id: "fish-1", kind: "golden_fish", reward: 80,
  }]]);
  const invalidEvents = [
    { hit: true, amount: 1, reward: 80, entity_type: "golden_fish", fish_id: "missing-fish" },
    { hit: true, amount: 1, reward: 80, entity_type: "fish", fish_id: "fish-1" },
    { hit: true, amount: 1, reward: 79, entity_type: "golden_fish", fish_id: "fish-1" },
  ];
  for (const payload of invalidEvents) {
    assert.throws(
      () => applyWorldEvent(fish, { type: "shot_resolved", payload }),
      /invalid_world_event/,
    );
    assert.deepEqual([...fish.keys()], ["fish-1"]);
  }
});

test("rejects malformed shot resolutions without mutating the world", () => {
  const fish = new Map([["fish-1", { fish_id: "fish-1" }]]);
  const invalidPayloads = [
    { hit: true, amount: 5, reward: 10, entity_type: "fish", fish_id: null },
    { hit: true, amount: 51, reward: 10, entity_type: "fish", fish_id: "fish-1" },
    { hit: true, amount: 5, reward: 0, entity_type: "fish", fish_id: "fish-1" },
    { hit: true, amount: 5, reward: 1, entity_type: "bomb", fish_id: "fish-1" },
    { hit: false, amount: 1, reward: 0, entity_type: "fish", fish_id: null },
    { hit: false, amount: 1, reward: 1, entity_type: null, fish_id: null },
    { hit: "yes", amount: 1, reward: 0, entity_type: null, fish_id: null },
  ];
  for (const payload of invalidPayloads) {
    assert.throws(() => applyWorldEvent(fish, { type: "shot_resolved", payload }), /invalid_world_event/);
    assert.deepEqual([...fish.keys()], ["fish-1"]);
  }
});

test("rejects unsupported world event types", () => {
  assert.throws(
    () => applyWorldEvent(new Map(), { type: "unknown", payload: {} }),
    /unsupported_world_event/,
  );
});

test("validates movement payloads before atomically mutating any fish", () => {
  const first = { fish_id: "first", x: 0.2, y: 0.3, vx: 0.1, vy: 0.1 };
  const second = { fish_id: "second", x: 0.4, y: 0.5, vx: 0.1, vy: 0.1 };
  const fish = new Map([["first", first], ["second", second]]);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_moved", payload: { dt: 1, moved_fish: 1 },
  }), /invalid_world_event/);
  assert.deepEqual(first, { fish_id: "first", x: 0.2, y: 0.3, vx: 0.1, vy: 0.1 });
  assert.deepEqual(second, { fish_id: "second", x: 0.4, y: 0.5, vx: 0.1, vy: 0.1 });
  second.x = Number.NaN;
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_moved", payload: { dt: 1, moved_fish: 2 },
  }), /invalid_world_event/);
  assert.deepEqual(first, { fish_id: "first", x: 0.2, y: 0.3, vx: 0.1, vy: 0.1 });
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_moved", payload: { dt: 1, moved_fish: 2, ignored: true },
  }), /invalid_world_event/);
});

test("rejects duplicate removal IDs and extra fields without partial deletion", () => {
  const fish = new Map([
    ["first", { fish_id: "first" }],
    ["second", { fish_id: "second" }],
  ]);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_removed", payload: { fish_ids: ["first", "first"] },
  }), /invalid_world_event/);
  assert.deepEqual([...fish.keys()], ["first", "second"]);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_removed", payload: { fish_ids: ["first"], unexpected: true },
  }), /invalid_world_event/);
  assert.deepEqual([...fish.keys()], ["first", "second"]);
});

test("applies authoritative batch fish removals and new spawns", () => {
  const fish = new Map([["old-1", { fish_id: "old-1" }], ["old-2", { fish_id: "old-2" }]]);
  applyWorldEvent(fish, {
    type: "fish_removed",
    payload: { fish_ids: ["old-1", "old-2"] },
  });
  assert.equal(fish.size, 0);
  applyWorldEvent(fish, {
    type: "fish_spawned",
    payload: {
      entities: [{
        fish_id: "new-golden", kind: "golden_fish", x: 0.3, y: 0.4,
        vx: 0.1, vy: 0, radius: 0.05, reward: 80,
      }],
    },
  });
  assert.equal(fish.size, 1);
  assert.equal(fish.get("new-golden").kind, "golden_fish");
  assert.equal(fish.get("new-golden").reward, 80);
});

test("accepts a coordinated four-fish wave from all ocean edges", () => {
  const fish = new Map();
  const entities = [
    { fish_id: "left", kind: "fish", x: 0, y: 0.25, vx: 0.02, vy: 0, radius: 0.03, reward: 5 },
    { fish_id: "right", kind: "fish", x: 1, y: 0.35, vx: -0.02, vy: 0, radius: 0.03, reward: 5 },
    { fish_id: "top", kind: "golden_fish", x: 0.45, y: 0, vx: 0, vy: 0.02, radius: 0.04, reward: 80 },
    { fish_id: "bottom", kind: "fish", x: 0.65, y: 1, vx: 0, vy: -0.02, radius: 0.03, reward: 10 },
  ];
  applyWorldEvent(fish, { type: "fish_spawned", payload: { entities } });
  assert.equal(fish.size, 4);
  assert.deepEqual([...fish.keys()], ["left", "right", "top", "bottom"]);
});

test("rejects duplicate IDs in a spawn event and IDs already in the world", () => {
  const fish = new Map([["existing", { fish_id: "existing" }]]);
  const entity = {
    fish_id: "new", kind: "fish", x: 0.5, y: 0.5, vx: 0, vy: 0, radius: 0.05, reward: 1,
  };
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_spawned", payload: { entities: [entity, { ...entity }] },
  }), /invalid_world_fish/);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_spawned", payload: { entities: [{ ...entity, fish_id: "existing" }] },
  }), /duplicate_world_fish_id/);
  assert.deepEqual([...fish.keys()], ["existing"]);
});

test("rejects malformed spawn and batch removal events", () => {
  const fish = new Map();
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_spawned", payload: { entities: [{ fish_id: "bad" }] },
  }), /invalid_world_fish/);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_removed", payload: { fish_ids: ["valid", 42] },
  }), /invalid_world_event/);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_spawned", payload: { entities: [{}, {}, {}] },
   }), /invalid_world_fish/);
});

test("rejects an over-cap spawn atomically without mutating the current world", () => {
  const fish = new Map();
  for (let i = 0; i < 24; i += 1) {
    fish.set(`existing-${i}`, { fish_id: `existing-${i}` });
  }
  const before = [...fish.entries()];
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_spawned",
    payload: {
      entities: [{
        fish_id: "one-too-many", kind: "fish", x: 0.5, y: 0.5,
        vx: 0, vy: 0, radius: 0.05, reward: 1,
      }],
    },
  }), /world_population_limit_exceeded/);
  assert.equal(fish.size, 24);
  assert.deepEqual([...fish.entries()], before);
});

test("clamps the shot slider to the supported virtual coin range", () => {
  assert.equal(clampShotAmount("0"), 1);
  assert.equal(clampShotAmount("50"), 50);
  assert.equal(clampShotAmount("75"), 50);
  assert.throws(() => clampShotAmount("2.5"), /invalid_shot_amount/);
});

test("keeps the account restriction notice above recoverable world-event errors", () => {
  assert.equal(worldEventErrorMessage(true), null);
  assert.match(worldEventErrorMessage(false), /world update could not be applied/);
});

test("shows account setup as a non-retryable balance state", () => {
  assert.match(balanceErrorMessage({ code: "player_account_not_initialized" }), /account.*not been created/i);
  assert.match(balanceErrorMessage({ code: "telegram_auth_required" }), /reopen.*Telegram/);
  assert.match(balanceErrorMessage({ code: "balance_service_unreachable" }), /temporarily unavailable.*Retrying/);
});

test("shows a permanent account restriction when the shot API rejects a newly banned player", () => {
  assert.match(shotErrorMessage({ code: "player_banned" }), /restricted.*disabled/);
  assert.match(shotErrorMessage({ code: "telegram_auth_required" }), /reopen.*Telegram/);
  assert.match(shotErrorMessage({ code: "shot_service_unreachable" }), /temporarily unavailable/);
});

test("shows distinct feedback for golden fish and arcade hazards", () => {
  assert.match(shotResultMessage({ ok: true, hit: true, entity_type: "golden_fish", reward: 80 }), /Golden fish.*80/);
  assert.match(shotResultMessage({ ok: true, hit: true, entity_type: "shark", reward: 30 }), /Shark defeated.*30.*virtual coins/);
  assert.match(shotResultMessage({ ok: true, hit: true, entity_type: "strong_scorpion", reward: 15000 }), /Strong scorpion defeated.*15000.*virtual coins/);
  assert.match(shotResultMessage({ ok: true, hit: true, entity_type: "scorpion", reward: 120 }), /Scorpion defeated.*120.*virtual coins/);
  assert.match(shotResultMessage({ ok: true, hit: true, entity_type: "bomb", reward: 780 }), /Bomb cleared.*780.*virtual coins/);
  assert.match(shotResultMessage({ ok: true, hit: false }), /no fish hit/);
  assert.match(shotResultMessage({ ok: false, error: "insufficient_virtual_coins" }), /Not enough/);
  assert.match(shotResultMessage({ ok: false, error: "player_banned" }), /restricted.*disabled/);
});

test("creates short-lived visual feedback from authoritative shot results", () => {
  assert.deepEqual(
    createShotFeedbackEffect({ ok: true, hit: true, entity_type: "golden_fish", reward: 80 }, 0.4, 0.6, 100),
    { label: "GOLDEN +80", tone: "gold", impact: true, x: 0.4, y: 0.6, createdAt: 100 },
  );
  assert.equal(createShotFeedbackEffect({ ok: true, hit: false }, 0.2, 0.3, 100).label, "MISS");
  assert.equal(createShotFeedbackEffect({ ok: true, hit: false }, 0.2, 0.3, 100).impact, false);
  const sharkEffect = createShotFeedbackEffect(
    { ok: true, hit: true, entity_type: "shark", reward: 30 }, 0.2, 0.3, 100,
  );
  assert.equal(sharkEffect.label, "SHARK +30");
  assert.equal(sharkEffect.tone, "shark");
  assert.equal(sharkEffect.impact, true);
  for (const [kind, label, tone] of [
    ["scorpion", "SCORPION +120", "scorpion"],
    ["bomb", "BOMB +780", "bomb"],
  ]) {
    const effect = createShotFeedbackEffect(
      { ok: true, hit: true, entity_type: kind, reward: kind === "scorpion" ? 120 : 780 }, 0.2, 0.3, 100,
    );
    assert.equal(effect.label, label);
    assert.equal(effect.tone, tone);
    assert.equal(effect.impact, true);
  }
  assert.equal(createShotFeedbackEffect({ ok: false }, 0.2, 0.3, 100).tone, "warning");
  assert.equal(createShotFeedbackEffect({ ok: false }, 0.2, 0.3, 100).impact, false);
  assert.throws(() => createShotFeedbackEffect({ ok: true, hit: true, reward: -1 }, 0.2, 0.3, 100), /invalid_shot_feedback/);
  assert.throws(() => createShotFeedbackEffect({ ok: true }, 1.1, 0.3, 100), /invalid_shot_feedback/);
});

test("builds shared hit feedback from the authoritative fish position", () => {
  const fish = new Map([["fish-1", {
    fish_id: "fish-1", x: 0.42, y: 0.63, radius: 0.035, kind: "golden_fish", reward: 80,
  }]]);
  const event = {
    type: "shot_resolved",
    payload: {
      hit: true, amount: 5, reward: 80,
      entity_type: "golden_fish", fish_id: "fish-1",
    },
  };
  assert.deepEqual(createWorldShotFeedback(event, fish, 123), {
    label: "GOLDEN +80", tone: "gold", impact: true,
    x: 0.42, y: 0.63, createdAt: 123,
    entityKind: "golden_fish", entityRadius: 0.035, rewardAmount: 80,
  });
  assert.equal(createWorldShotFeedback({
    type: "shot_resolved",
    payload: { hit: false, amount: 1, reward: 0, entity_type: null, fish_id: null },
  }, fish, 123), null);
  assert.throws(() => createWorldShotFeedback(event, {}, 123), /invalid_world_shot_feedback/);
  assert.throws(() => createWorldShotFeedback(event, fish, -1), /invalid_world_shot_feedback/);
});

test("processes a shared hit before removing its fish from the local world", () => {
  const fish = new Map([["fish-2", {
    fish_id: "fish-2", x: 0.31, y: 0.72, radius: 0.025, kind: "fish", reward: 5,
  }]]);
  const event = {
    type: "shot_resolved",
    payload: {
      hit: true, amount: 2, reward: 5, entity_type: "fish", fish_id: "fish-2",
    },
  };

  const feedback = createWorldShotFeedback(event, fish, 456);
  applyWorldEvent(fish, event);

  assert.deepEqual(feedback, {
    label: "+5", tone: "reward", impact: true,
    x: 0.31, y: 0.72, createdAt: 456,
    entityKind: "fish", entityRadius: 0.025, rewardAmount: 5,
  });
  assert.equal(fish.has("fish-2"), false, "the authoritative hit removes the fish");
  assert.equal(createWorldShotFeedback(event, fish, 457), null,
    "a repeated hit cannot create another impact after the fish is removed");
});

test("awards strong scorpion rewards as 300 times the shot amount", () => {
  for (const amount of [1, 2, 3, 4, 50]) {
    const reward = amount * 300;
    const fish = new Map([["strong", {
      fish_id: "strong", x: 0.3, y: 0.7, kind: "strong_scorpion", reward: 0,
    }]]);
    const event = {
      type: "shot_resolved",
      payload: {
        hit: true, amount, reward, entity_type: "strong_scorpion", fish_id: "strong",
      },
    };
    const feedback = createWorldShotFeedback(event, fish, 123);
    assert.equal(feedback.label, "STRONG SCORPION +" + reward);
    assert.equal(feedback.impact, true);
    applyWorldEvent(fish, event);
    assert.equal(fish.has("strong"), false);
  }
  const fish = new Map([["strong", {
    fish_id: "strong", x: 0.3, y: 0.7, kind: "strong_scorpion", reward: 0,
  }]]);
  assert.throws(() => applyWorldEvent(fish, {
    type: "shot_resolved",
    payload: {
      hit: true, amount: 2, reward: 599, entity_type: "strong_scorpion", fish_id: "strong",
    },
  }), /invalid_world_event/);
});

test("shows synchronized reward impacts for scorpions and bombs", () => {
  for (const [kind, label] of [
    ["scorpion", "SCORPION +120"],
    ["bomb", "BOMB +780"],
  ]) {
    const fish = new Map([[kind, {
      fish_id: kind, x: 0.25, y: 0.75, kind, reward: kind === "scorpion" ? 120 : 780,
    }]]);
    const event = {
      type: "shot_resolved",
      payload: {
        hit: true, amount: 3, reward: kind === "scorpion" ? 120 : 780, entity_type: kind, fish_id: kind,
      },
    };

    const feedback = createWorldShotFeedback(event, fish, 789);
    applyWorldEvent(fish, event);

    assert.equal(feedback.label, label);
    assert.equal(feedback.impact, true);
    assert.equal(feedback.x, 0.25);
    assert.equal(feedback.y, 0.75);
    assert.equal(fish.has(kind), false);
  }
});

test("animates a distinct bomb explosion shockwave", () => {
  const start = bombExplosionMotion(0);
  const middle = bombExplosionMotion(0.5);
  const end = bombExplosionMotion(1);
  assert.ok(middle.radius > start.radius);
  assert.ok(middle.innerRadius > start.innerRadius);
  assert.ok(start.flashAlpha === 1);
  assert.ok(end.alpha === 0 && end.flashAlpha === 0);
  assert.ok(start.ringWidth > end.ringWidth);
  assert.ok(middle.rayOuter > start.rayOuter);
  assert.ok(middle.rayInner > start.rayInner);
  assert.ok(middle.smokeRadius > start.smokeRadius);
  assert.ok(start.smokeAlpha > end.smokeAlpha);
  assert.ok(start.coreRadius > end.coreRadius);
  assert.throws(() => bombExplosionMotion(-0.1), /invalid_bomb_explosion_progress/);
  assert.throws(() => bombExplosionMotion(1.1), /invalid_bomb_explosion_progress/);
});

test("uses distinct readable impact colors for each arcade entity", () => {
  const kinds = ["fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"];
  const colors = kinds.map(impactColorForEntity);
  assert.equal(new Set(colors).size, kinds.length);
  assert.equal(impactColorForEntity("golden_fish"), "#ffe08a");
  assert.equal(impactColorForEntity("strong_scorpion"), "#ff79d1");
  assert.throws(() => impactColorForEntity("unknown"), /invalid_impact_entity_kind/);
});

test("creates deterministic radial arcade impact particles", () => {
  const effect = { x: 0.4, y: 0.6, createdAt: 123 };
  const first = impactParticlePosition(effect, 0, 0.5);
  assert.deepEqual(first, impactParticlePosition(effect, 0, 0.5));
  assert.notDeepEqual(first, impactParticlePosition(effect, 6, 0.5));
  assert.deepEqual(impactParticlePosition(effect, 3, 0), {
    x: effect.x + Math.cos((Math.PI * 2 * 3) / 12 + 0.026) * 10,
    y: effect.y + Math.sin((Math.PI * 2 * 3) / 12 + 0.026) * 10,
  });
  const midSpark = impactParticlePosition(effect, 0, 0.5);
  const linearDistance = 10 + 0.5 * 24;
  assert.ok(Math.hypot(midSpark.x - effect.x, midSpark.y - effect.y) > linearDistance);
  assert.ok(midSpark.y > effect.y, "spark should drift gently downward as it fades");
  assert.throws(() => impactParticlePosition(effect, 12, 0.5), /invalid_impact_particle/);
  assert.throws(() => impactParticlePosition(effect, 0, 1.1), /invalid_impact_particle/);
});

test("launches each projectile from the cannon muzzle in its fired direction", () => {
  assert.deepEqual(projectileMuzzleOrigin({ x: 100, y: 200 }, 0), { x: 136, y: 200 });
  const upward = projectileMuzzleOrigin({ x: 100, y: 200 }, -Math.PI / 2, 40);
  assert.ok(Math.abs(upward.x - 100) < 1e-10);
  assert.ok(Math.abs(upward.y - 160) < 1e-10);
  assert.throws(() => projectileMuzzleOrigin({ x: 0, y: 0 }, 0, -1), /invalid_projectile_muzzle_origin/);
  assert.throws(() => projectileMuzzleOrigin({ x: 0, y: 0 }, Infinity), /invalid_projectile_muzzle_origin/);
});



test("smoothly counts only between authoritative virtual coin balances", () => {
  assert.equal(coinCounterValue(100, 200, 0), 100);
  assert.equal(coinCounterValue(100, 200, 1), 200);
  assert.ok(coinCounterValue(100, 200, 0.5) > 100);
  assert.ok(coinCounterValue(100, 200, 0.5) < 200);
  assert.equal(coinCounterValue(200, 100, 1), 100);
  assert.throws(() => coinCounterValue(-1, 10, 0.5), /invalid_coin_counter_value/);
  assert.throws(() => coinCounterValue(0, 10, 1.1), /invalid_coin_counter_value/);
  assert.throws(() => coinCounterValue(0.5, 10, 0.5), /invalid_coin_counter_value/);
});

test("animates confirmed virtual coin rewards with a rising glowing popup", () => {
  const start = rewardPopupMotion(0);
  const middle = rewardPopupMotion(0.5);
  const end = rewardPopupMotion(1);
  assert.equal(start.lift, 0);
  assert.equal(start.alpha, 1);
  const impact = entityDespawnMotion(0.125);
  assert.ok(impact.scaleX > impact.scale, "hit reaction should stretch horizontally");
  assert.ok(impact.scaleY < impact.scale, "hit reaction should squash vertically");
  assert.ok(middle.lift > 0 && middle.lift < 52);
  assert.ok(middle.alpha > 0 && middle.alpha < 1);
  assert.ok(middle.scale > 0.78);
  const bounce = rewardPopupMotion(0.2);
  assert.ok(bounce.scale > 1.1, "reward popup should briefly overshoot before settling");
  assert.ok(end.scale > 1.09 && end.scale < 1.11);
  assert.equal(end.lift, 52);
  assert.equal(end.alpha, 0);
  assert.throws(() => rewardPopupMotion(-0.1), /invalid_reward_popup_progress/);
  assert.throws(() => rewardPopupMotion(1.1), /invalid_reward_popup_progress/);
});

test("animates a cosmetic projectile along the aimed path", () => {
  assert.deepEqual(
    projectilePoint({ x: 0.5, y: 1 }, { x: 0.25, y: 0.2 }, 0.5),
    { x: 0.375, y: 0.6 },
  );
  assert.throws(
    () => projectilePoint({ x: 0, y: 0 }, { x: 1, y: 1 }, 1.1),
    /invalid_projectile/,
  );
});

test("adds stable cosmetic swim motion without changing server coordinates", () => {
  const first = fishVisualOffset("fish-123", 20);
  assert.equal(first, fishVisualOffset("fish-123", 20));
  assert.notEqual(first, fishVisualOffset("fish-123", 40));
  assert.ok(Math.abs(first) <= 3.5);
  assert.throws(() => fishVisualOffset("", 1), /invalid_fish_animation/);
});

test("gives each fish a stable individual tail-swimming rhythm", () => {
  const first = fishTailSwing("fish-123", 20, 40);
  assert.equal(first, fishTailSwing("fish-123", 20, 40));
  assert.notEqual(first, fishTailSwing("fish-123", 40, 40));
  assert.notEqual(first, fishTailSwing("fish-124", 20, 40));
  assert.ok(Math.abs(first) <= 40 * 0.16);
  assert.throws(() => fishTailSwing("", 1, 40), /invalid_fish_animation/);
  assert.throws(() => fishTailSwing("fish-123", 1, 0), /invalid_fish_animation/);
});

test("animates independent bounded pectoral fin flutter per fish", () => {
  const first = fishFinFlutter("fish-123", 20, 40);
  assert.equal(first, fishFinFlutter("fish-123", 20, 40));
  assert.notEqual(first, fishFinFlutter("fish-123", 40, 40));
  assert.notEqual(first, fishFinFlutter("fish-124", 20, 40));
  assert.ok(Math.abs(first) <= 40 * 0.075);
  assert.throws(() => fishFinFlutter("", 1, 40), /invalid_fish_animation/);
  assert.throws(() => fishFinFlutter("fish-123", 1, 0), /invalid_fish_animation/);
});

test("small fish flutter fins faster than large fish", () => {
  const small = Array.from({ length: 100 }, (_, frame) => fishFinFlutter("fin-size", frame, 40, 0.02));
  const medium = Array.from({ length: 100 }, (_, frame) => fishFinFlutter("fin-size", frame, 40, 0.05));
  const large = Array.from({ length: 100 }, (_, frame) => fishFinFlutter("fin-size", frame, 40, 0.09));
  assert.notDeepEqual(small, medium);
  assert.notDeepEqual(medium, large);
  assert.ok(small.every((value) => Math.abs(value) <= 40 * 0.075));
  assert.ok(large.every((value) => Math.abs(value) <= 40 * 0.084));
  assert.throws(() => fishFinFlutter("fin-size", 1, 40, 0), /invalid_fish_animation/);
});

test("assigns stable natural marking patterns to individual fish", () => {
  const first = fishMarkingStyle("fish-101");
  assert.deepEqual(first, fishMarkingStyle("fish-101"));
  assert.ok(["spots", "stripes", "speckles", "plain"].includes(first.pattern));
  assert.ok(first.count >= 2 && first.count <= 4);
  assert.ok(first.offset >= 0 && first.offset < 1);
  const styles = new Set(["fish-101", "fish-102", "fish-103", "fish-104", "fish-105"]
    .map((id) => fishMarkingStyle(id).pattern));
  assert.ok(styles.size > 1);
  assert.throws(() => fishMarkingStyle(""), /invalid_fish_markings/);
});

test("assigns stable distinct color palettes to fish without changing golden fish identity", () => {
  const first = fishColorPalette("fish-a");
  assert.deepEqual(first, fishColorPalette("fish-a"));
  assert.notDeepEqual(first, fishColorPalette("fish-b"));
  assert.equal(fishColorPalette("gold", "golden_fish").mid, "#ffc83d");
  assert.ok(first.light.startsWith("#"));
  assert.throws(() => fishColorPalette(""), /invalid_fish_palette/);
  assert.throws(() => fishColorPalette("fish-a", "shark"), /invalid_fish_palette/);
});

test("animates deterministic scorpion claw snaps", () => {
  const first = scorpionClawSnap("scorpion-1", 12);
  assert.equal(first, scorpionClawSnap("scorpion-1", 12));
  assert.notEqual(first, scorpionClawSnap("scorpion-1", 30));
  assert.ok(first >= 0 && first <= 1);
  assert.throws(() => scorpionClawSnap("", 1), /invalid_scorpion_animation/);
  assert.throws(() => scorpionClawSnap("scorpion-1", -1), /invalid_scorpion_animation/);
});

test("animates a bounded shark danger warning pulse", () => {
  const first = sharkThreatPulse("shark-1", 12);
  assert.equal(first, sharkThreatPulse("shark-1", 12));
  assert.notEqual(first, sharkThreatPulse("shark-1", 30));
  assert.ok(first >= 0 && first <= 1);
  assert.throws(() => sharkThreatPulse("", 1), /invalid_shark_animation/);
  assert.throws(() => sharkThreatPulse("shark-1", -1), /invalid_shark_animation/);
});

test("animates a bounded shark jaw opening cycle", () => {
  const first = sharkJawOpen("shark-1", 12);
  assert.equal(first, sharkJawOpen("shark-1", 12));
  assert.notEqual(first, sharkJawOpen("shark-1", 60));
  assert.ok(first >= 0 && first <= 1);
  assert.throws(() => sharkJawOpen("", 1), /invalid_shark_animation/);
  assert.throws(() => sharkJawOpen("shark-1", -1), /invalid_shark_animation/);
});

test("animates the shark tail fin smoothly and deterministically", () => {
  const first = sharkFinSway("shark-1", 12);
  assert.equal(first, sharkFinSway("shark-1", 12));
  assert.notEqual(first, sharkFinSway("shark-1", 30));
  assert.ok(first >= -0.12 && first <= 0.12);
  assert.throws(() => sharkFinSway("", 1), /invalid_shark_animation/);
  assert.throws(() => sharkFinSway("shark-1", -1), /invalid_shark_animation/);
});

test("gives each fish a stable varied body silhouette", () => {
  const first = fishBodyProfile("fish-a");
  assert.deepEqual(first, fishBodyProfile("fish-a"));
  assert.notDeepEqual(first, fishBodyProfile("fish-b"));
  const golden = fishBodyProfile("fish-a", "golden_fish");
  assert.ok(golden.length > first.length);
  assert.ok(golden.height > first.height);
  assert.ok(first.length >= 0.88 && first.length <= 1.08);
  assert.ok(first.height >= 0.82 && first.height <= 1.12);
  assert.ok(first.tailFork >= 0.62 && first.tailFork <= 0.88);
  assert.ok(first.dorsal >= 0.88 && first.dorsal <= 1.24);
  assert.ok(first.pectoral >= 0.84 && first.pectoral <= 1.18);
  assert.notEqual(first.tailFork, fishBodyProfile("fish-c").tailFork);
  assert.throws(() => fishBodyProfile(""), /invalid_fish_body_profile/);
  assert.throws(() => fishBodyProfile("fish-a", "shark"), /invalid_fish_body_profile/);
});

test("assigns stable bounded cosmetic size variation to each fish", () => {
  const first = fishVisualScale("fish-123");
  assert.equal(first, fishVisualScale("fish-123"));
  assert.notEqual(first, fishVisualScale("fish-124"));
  assert.ok(first >= 0.88 && first <= 1.12);
  assert.throws(() => fishVisualScale(""), /invalid_fish_animation/);
});

test("previews the nearest fish inside the authoritative hit radius", () => {
  const fish = new Map([
    ["far", { fish_id: "far", kind: "fish", x: 0.52, y: 0.5, vx: 0, vy: 0, radius: 0.04 }],
    ["near", { fish_id: "near", kind: "golden_fish", x: 0.505, y: 0.5, vx: 0, vy: 0, radius: 0.04 }],
    ["outside", { fish_id: "outside", kind: "shark", x: 0.8, y: 0.5, vx: 0, vy: 0, radius: 0.02 }],
  ]);
  assert.equal(findAimTarget(fish, { x: 0.5, y: 0.5 }).fishId, "near");
  assert.equal(findAimTarget(fish, { x: 0.7, y: 0.5 }), null);
  const moving = new Map([["edge", {
    fish_id: "edge", kind: "fish", x: 0.99, y: 0.5, vx: 0.1, vy: 0, radius: 0.03,
  }]]);
  assert.equal(findAimTarget(moving, { x: 0.005, y: 0.5 }, 0.1), null);
  assert.throws(() => findAimTarget(fish, { x: 2, y: 0.5 }), /invalid_aim_target/);
});

test("assists shots toward the nearest fish only when the aim is inside its hit radius", () => {
  const fish = new Map([["target", {
    fish_id: "target", kind: "golden_fish", x: 0.52, y: 0.5,
    vx: 0.1, vy: -0.05, radius: 0.04,
  }]]);
  assert.deepEqual(assistedAimPoint(fish, { x: 0.51, y: 0.5 }, 0.1), {
    x: 0.53, y: 0.495, fishId: "target",
  });
  assert.deepEqual(assistedAimPoint(fish, { x: 0.8, y: 0.5 }, 0.1), {
    x: 0.8, y: 0.5, fishId: null,
  });
  assert.throws(() => assistedAimPoint(fish, { x: -1, y: 0.5 }), /invalid_aim_target/);
});

test("smooths fish display between server ticks without mutating authoritative state", () => {
  const fish = { x: 0.98, y: 0.2, vx: 0.2, vy: -0.1 };
  const original = { ...fish };
  assert.deepEqual(fishDisplayPosition(fish, 0), { x: 0.98, y: 0.2 });
  const halfway = fishDisplayPosition(fish, 0.1);
  assert.ok(Math.abs(halfway.x - 1.0) < 1e-9);
  assert.ok(Math.abs(halfway.y - 0.19) < 1e-9);
  assert.deepEqual(fish, original);
  assert.throws(() => fishDisplayPosition(fish, 0.21), /invalid_fish_display_position/);
  assert.throws(() => fishDisplayPosition({ ...fish, x: 2 }, 0.1), /invalid_fish_display_position/);
});

test("faces fish along server velocity and rejects a zero direction", () => {
  assert.equal(fishFacingAngle(1, 0), 0);
  assert.ok(Math.abs(fishFacingAngle(0, 1) - Math.PI / 2) < 1e-12);
  assert.equal(fishFacingAngle(0, 0), 0);
});

test("adds a subtle, distinct swimming turn to each fish", () => {
  const first = fishSwimSway("fish-a", 20);
  assert.equal(first, fishSwimSway("fish-a", 20));
  assert.notEqual(first, fishSwimSway("fish-a", 40));
  assert.notEqual(first, fishSwimSway("fish-b", 20));
  for (let frame = 0; frame < 240; frame += 1) {
    assert.ok(Math.abs(fishSwimSway("fish-a", frame)) <= 0.055);
  }
  assert.throws(() => fishSwimSway("", 0), /invalid_fish_animation/);
  assert.throws(() => fishSwimSway("fish-a", -1), /invalid_fish_animation/);
});

test("keeps one continuous render position without opposite-edge copies", () => {
  assert.deepEqual(
    fishRenderPositions(4, 50, 10, 100, 100),
    [{ x: 4, y: 50 }],
  );
  assert.deepEqual(
    fishRenderPositions(96, 4, 10, 100, 100),
    [{ x: 96, y: 4 }],
  );
  assert.throws(() => fishRenderPositions(0, 0, -1, 100, 100), /invalid_fish_render_position/);
});


test("gives golden fish a gentle bounded pulsing aura", () => {
  const first = goldenFishAura(20, 40);
  assert.deepEqual(first, goldenFishAura(20, 40));
  assert.notEqual(first.radius, goldenFishAura(40, 40).radius);
  assert.ok(first.radius >= 40 * 0.72 && first.radius <= 40 * 0.84);
  assert.ok(first.alpha >= 0.18 && first.alpha <= 0.38);
  assert.throws(() => goldenFishAura(-1, 40), /invalid_golden_fish_aura/);
  assert.throws(() => goldenFishAura(1, 0), /invalid_golden_fish_aura/);
});

test("animates bounded rising ambient bubbles without changing game state", () => {
  const first = ambientBubblePosition(3, 120, 360, 640);
  assert.deepEqual(first, ambientBubblePosition(3, 120, 360, 640));
  assert.notDeepEqual(first, ambientBubblePosition(3, 180, 360, 640));
  assert.ok(first.x >= 0 && first.x < 360);
  assert.ok(first.y >= -14 && first.y <= 654);
  assert.ok(first.radius >= 1.5 && first.radius <= 3.3);
  assert.throws(() => ambientBubblePosition(-1, 0, 360, 640), /invalid_ambient_bubble/);
  assert.throws(() => ambientBubblePosition(18, 0, 360, 640), /invalid_ambient_bubble/);
  assert.throws(() => ambientBubblePosition(0, -1, 360, 640), /invalid_ambient_bubble/);
  assert.throws(() => ambientBubblePosition(0, 0, 0, 640), /invalid_ambient_bubble/);
});

test("adds a brief bounded camera shake only around confirmed impacts", () => {
  const atImpact = impactShakeOffset(1000, 1000);
  assert.equal(atImpact.x, 0);
  assert.equal(atImpact.y, 2.5);
  const during = impactShakeOffset(1045, 1000);
  assert.ok(Math.abs(during.x) <= 4);
  assert.ok(Math.abs(during.y) <= 2.5);
  assert.deepEqual(impactShakeOffset(1180, 1000), { x: 0, y: 0 });
  assert.deepEqual(impactShakeOffset(900, 1000), { x: 0, y: 0 });
  assert.throws(() => impactShakeOffset(-1, 0), /invalid_impact_shake/);
});

test("adds subtle deterministic buoyant motion to each fish sprite", () => {
  const first = fishBodyBob("fish-a", 20, 40);
  assert.equal(first, fishBodyBob("fish-a", 20, 40));
  assert.notEqual(first, fishBodyBob("fish-a", 40, 40));
  assert.notEqual(first, fishBodyBob("fish-b", 20, 40));
  for (let frame = 0; frame < 200; frame += 1) {
    assert.ok(Math.abs(fishBodyBob("fish-a", frame, 40)) <= 1.2);
  }
  assert.throws(() => fishBodyBob("", 0, 40), /invalid_fish_animation/);
  assert.throws(() => fishBodyBob("fish-a", -1, 40), /invalid_fish_animation/);
  assert.throws(() => fishBodyBob("fish-a", 1, 0), /invalid_fish_animation/);
});

test("gives each fish a distinct, volume-preserving body undulation", () => {
  const first = fishBodyFlex("fish-a", 20);
  assert.deepEqual(first, fishBodyFlex("fish-a", 20));
  assert.notDeepEqual(first, fishBodyFlex("fish-a", 40));
  assert.notDeepEqual(first, fishBodyFlex("fish-b", 20));
  for (let frame = 0; frame < 240; frame += 1) {
    const flex = fishBodyFlex("fish-a", frame);
    assert.ok(flex.scaleX >= 0.976 && flex.scaleX <= 1.024);
    assert.ok(flex.scaleY >= 0.971 && flex.scaleY <= 1.029);
  }
  assert.throws(() => fishBodyFlex("", 0), /invalid_fish_animation/);
  assert.throws(() => fishBodyFlex("fish-a", -1), /invalid_fish_animation/);
});

test("animates gentle, staggered gill breathing for each fish", () => {
  const values = Array.from({ length: 120 }, (_, frame) => fishGillPulse("fish-a", frame));
  assert.equal(values[20], fishGillPulse("fish-a", 20));
  assert.ok(values.every(value => value >= 0.78 && value <= 1));
  assert.ok(new Set(values).size > 20);
  const other = Array.from({ length: 120 }, (_, frame) => fishGillPulse("fish-b", frame));
  assert.notDeepEqual(values, other);
  assert.throws(() => fishGillPulse("", 0), /invalid_fish_animation/);
  assert.throws(() => fishGillPulse("fish-a", -1), /invalid_fish_animation/);
});

test("adds a subtle deterministic scale shimmer that varies by fish and frame", () => {
  const first = fishScaleShimmer("fish-a", 20);
  assert.equal(first, fishScaleShimmer("fish-a", 20));
  assert.notEqual(first, fishScaleShimmer("fish-a", 80));
  assert.notEqual(first, fishScaleShimmer("fish-b", 20));
  assert.ok(first >= 0.18 && first <= 0.56);
  assert.throws(() => fishScaleShimmer("", 0), /invalid_fish_animation/);
  assert.throws(() => fishScaleShimmer("fish-a", -1), /invalid_fish_animation/);
});

test("gives each fish a stable, staggered natural blink", () => {
  assert.equal(fishEyeOpenness("fish-a", 100), fishEyeOpenness("fish-a", 100));
  const values = Array.from({ length: 240 }, (_, frame) => fishEyeOpenness("fish-a", frame));
  assert.ok(values.every(value => value >= 0.16 && value <= 1));
  assert.ok(values.some(value => value < 0.2));
  assert.ok(values.some(value => value === 1));
  const other = Array.from({ length: 240 }, (_, frame) => fishEyeOpenness("fish-b", frame));
  assert.notDeepEqual(values, other);
  assert.throws(() => fishEyeOpenness("", 0), /invalid_fish_animation/);
  assert.throws(() => fishEyeOpenness("fish-a", -1), /invalid_fish_animation/);
});

test("animates a bounded spring-like cannon recoil after each shot", () => {
  assert.equal(cannonRecoil(1000, 1000), 8);
  assert.equal(cannonRecoil(1060, 1000), 2);
  assert.equal(cannonRecoil(1120, 1000), 0);
  assert.equal(cannonRecoil(1500, 1000), 0);
  assert.throws(() => cannonRecoil(999, 1000), /invalid_cannon_recoil/);
  assert.throws(() => cannonRecoil(-1, 0), /invalid_cannon_recoil/);
});

test("pauses animation frames when the game page is hidden or closed", () => {
  assert.equal(shouldRenderFrame(false, false), true);
  assert.equal(shouldRenderFrame(true, false), false);
  assert.equal(shouldRenderFrame(false, true), false);
  assert.equal(shouldRenderFrame(true, true), false);
});

test("retries transient balance failures with bounded exponential backoff", () => {
  assert.equal(balanceRetryDelay(1), 1000);
  assert.equal(balanceRetryDelay(2), 2000);
  assert.equal(balanceRetryDelay(3), 4000);
  assert.equal(balanceRetryDelay(4), 8000);
  for (const attempt of [0, 5, 1.5, "1"]) {
    assert.throws(() => balanceRetryDelay(attempt), /invalid_balance_retry_attempt/);
  }
});

test("refreshes balance on first world connection when initial balance is still unavailable", () => {
  assert.equal(shouldRefreshBalanceOnConnection(false, false), true);
  assert.equal(shouldRefreshBalanceOnConnection(false, true), false);
  assert.equal(shouldRefreshBalanceOnConnection(true, true), true);
  assert.equal(shouldRefreshBalanceOnConnection(true, false), true);
  assert.throws(() => shouldRefreshBalanceOnConnection(1, false), /invalid_balance_connection_state/);
  assert.throws(() => shouldRefreshBalanceOnConnection(false, null), /invalid_balance_connection_state/);
});

test("animates subtle, staggered mouth movement for each fish", () => {
  const values = Array.from({ length: 120 }, (_, frame) => fishMouthOpenness("fish-a", frame));
  assert.ok(values.every((value) => value >= 0.12 && value <= 0.5));
  assert.ok(new Set(values).size > 100);
  assert.notDeepEqual(values, Array.from({ length: 120 }, (_, frame) => fishMouthOpenness("fish-b", frame)));
  assert.equal(fishMouthOpenness("fish-a", 20), fishMouthOpenness("fish-a", 20));
  assert.throws(() => fishMouthOpenness("", 0), /invalid_fish_animation/);
  assert.throws(() => fishMouthOpenness("fish-a", -1), /invalid_fish_animation/);
});

test("keeps the aiming reticle visible with a gentle bounded pulse", () => {
  const radii = Array.from({ length: 120 }, (_, frame) => aimReticleRadius(frame));
  assert.ok(radii.every((radius) => radius >= 10 && radius <= 15));
  assert.ok(new Set(radii).size > 50);
  assert.equal(aimReticleRadius(25), aimReticleRadius(25));
  assert.throws(() => aimReticleRadius(-1), /invalid_aim_reticle_frame/);
});

test("enforces exact arcade reward boundaries on shared shot events", () => {
  const valid = [
    { entity_type: "fish", reward: 1 },
    { entity_type: "fish", reward: 1000 },
    { entity_type: "golden_fish", reward: 80 },
    { entity_type: "shark", reward: 30 },
    { entity_type: "shark", reward: 400 },
    { entity_type: "scorpion", reward: 120 },
    { entity_type: "strong_scorpion", reward: 15000, storedReward: 0 },
    { entity_type: "bomb", reward: 780 },
  ];
  for (const [index, item] of valid.entries()) {
    const id = "fish-" + index;
    const fish = new Map([[id, {
      fish_id: id, kind: item.entity_type, reward: item.storedReward ?? item.reward,
    }]]);
    assert.doesNotThrow(() => applyWorldEvent(fish, {
      type: "shot_resolved",
      payload: { hit: true, amount: 50, reward: item.reward, entity_type: item.entity_type, fish_id: id },
    }));
    assert.equal(fish.size, 0);
  }
  const invalid = [
    { entity_type: "fish", reward: 1001 },
    { entity_type: "golden_fish", reward: 79 },
    { entity_type: "golden_fish", reward: 81 },
    { entity_type: "shark", reward: 0 },
    { entity_type: "shark", reward: 1 },
    { entity_type: "shark", reward: 401 },
    { entity_type: "scorpion", reward: 119 },
    { entity_type: "strong_scorpion", reward: 1 },
    { entity_type: "bomb", reward: 779 },
  ];
  for (const item of invalid) {
    const fish = new Map([["target", { fish_id: "target", kind: item.entity_type, reward: item.reward }]]);
    assert.throws(() => applyWorldEvent(fish, {
      type: "shot_resolved",
      payload: { hit: true, amount: 1, reward: item.reward, entity_type: item.entity_type, fish_id: "target" },
    }), /invalid_world_event/);
    assert.equal(fish.size, 1);
  }
});


test("rejects client movement speeds outside the authoritative world entity limit", () => {
  const first = { fish_id: "first", x: 0.2, y: 0.3, vx: 0.05, vy: 0.05 };
  const second = { fish_id: "second", x: 0.4, y: 0.5, vx: 0.100001, vy: 0.05 };
  const fish = new Map([["first", first], ["second", second]]);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_moved", payload: { dt: 1, moved_fish: 2 },
  }), /invalid_world_event/);
  assert.deepEqual(first, { fish_id: "first", x: 0.2, y: 0.3, vx: 0.05, vy: 0.05 });
  assert.deepEqual(second, { fish_id: "second", x: 0.4, y: 0.5, vx: 0.100001, vy: 0.05 });
});



test("accepts exact authoritative movement speed boundaries and wraps positions", () => {
  const right = { fish_id: "right", x: 0.95, y: 0.5, vx: 0.1, vy: 0 };
  const left = { fish_id: "left", x: 0.05, y: 0.5, vx: -0.1, vy: 0 };
  const down = { fish_id: "down", x: 0.5, y: 0.05, vx: 0, vy: -0.1 };
  const up = { fish_id: "up", x: 0.5, y: 0.95, vx: 0, vy: 0.1 };
  const fish = new Map([right, left, down, up].map((item) => [item.fish_id, item]));
  assert.doesNotThrow(() => applyWorldEvent(fish, {
    type: "fish_moved", payload: { dt: 1, moved_fish: 4 },
  }));
  assert.ok(Math.abs(right.x - 1.05) < 1e-12);
  assert.ok(Math.abs(left.x + 0.05) < 1e-12);
  assert.ok(Math.abs(down.y + 0.05) < 1e-12);
  assert.ok(Math.abs(up.y - 1.05) < 1e-12);
});

test("rejects fish identifiers longer than the server protocol limit", () => {
  const fish = new Map([["valid", { fish_id: "valid", kind: "fish", reward: 5 }]]);
  assert.throws(() => applyWorldEvent(fish, {
    type: "fish_removed",
    payload: { fish_ids: ["x".repeat(65)] },
  }), /invalid_world_event/);
  assert.throws(() => applyWorldEvent(fish, {
    type: "shot_resolved",
    payload: {
      hit: true, amount: 1, reward: 5, entity_type: "fish", fish_id: "x".repeat(65),
    },
  }), /invalid_world_event/);
  assert.deepEqual([...fish.keys()], ["valid"]);
});

test("gives arcade entity classes distinct stable visual sizes", () => {
  const kinds = ["fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"];
  const scales = kinds.map((kind) => entityVisualScale(kind, "entity-visual-1"));
  assert.ok(scales[2] > scales[1]);
  assert.ok(scales[1] > scales[0]);
  assert.ok(scales[0] > scales[3]);
  assert.ok(scales[3] > scales[5]);
  assert.ok(scales[1] > scales[4] * 0.9);
  assert.deepEqual(scales, kinds.map((kind) => entityVisualScale(kind, "entity-visual-1")));
  assert.throws(() => entityVisualScale("unknown", "entity-1"), /invalid_entity_visual_scale/);
  assert.throws(() => entityVisualScale("fish", ""), /invalid_entity_visual_scale/);
});

test("gives scorpions short forward pounces with a stronger heavy variant", () => {
  const normal = scorpionPounceMotion("scorpion-alpha", 45);
  assert.deepEqual(normal, scorpionPounceMotion("scorpion-alpha", 45));
  assert.ok(normal.surge >= 0 && normal.surge <= 1);
  const normalSamples = Array.from({ length: 156 }, (_, frame) =>
    scorpionPounceMotion("scorpion-alpha", frame).surge);
  const strongSamples = Array.from({ length: 156 }, (_, frame) =>
    scorpionPounceMotion("scorpion-alpha", frame, "strong_scorpion").surge);
  assert.ok(Math.max(...normalSamples) > 0.9);
  assert.ok(Math.min(...normalSamples) < 0.01);
  assert.ok(Math.max(...strongSamples) > 0.9);
  assert.notDeepEqual(normalSamples, strongSamples);
  assert.throws(() => scorpionPounceMotion("", 1), /invalid_scorpion_animation/);
  assert.throws(() => scorpionPounceMotion("scorpion-alpha", -1), /invalid_scorpion_animation/);
  assert.throws(() => scorpionPounceMotion("scorpion-alpha", 1, "shark"), /invalid_scorpion_animation/);
});

test("gives sharks short, deterministic forward attack lunges", () => {
  const first = sharkLungeMotion("shark-alpha", 45);
  assert.deepEqual(first, sharkLungeMotion("shark-alpha", 45));
  assert.ok(first.surge >= 0 && first.surge <= 1);
  const samples = Array.from({ length: 180 }, (_, frame) =>
    sharkLungeMotion("shark-alpha", frame).surge);
  assert.ok(Math.max(...samples) > 0.9);
  assert.ok(Math.min(...samples) < 0.01);
  assert.throws(() => sharkLungeMotion("", 1), /invalid_shark_animation/);
  assert.throws(() => sharkLungeMotion("shark-alpha", -1), /invalid_shark_animation/);
});

test("animates hazard classes with stable, bounded motion personalities", () => {
  for (const kind of ["shark", "scorpion", "strong_scorpion", "bomb"]) {
    const first = hazardMotion(kind, "hazard-1", 30);
    const repeated = hazardMotion(kind, "hazard-1", 30);
    assert.deepEqual(first, repeated);
    assert.ok(Math.abs(first.rotation) <= 0.075);
    assert.ok(first.pulse >= 0 && first.pulse <= 1);
  }
  assert.notEqual(hazardMotion("shark", "hazard-1", 30).rotation,
    hazardMotion("shark", "hazard-1", 31).rotation);
  assert.throws(() => hazardMotion("fish", "hazard-1", 1), /invalid_hazard_motion/);
  assert.throws(() => hazardMotion("bomb", "", 1), /invalid_hazard_motion/);
});

test("animates a confirmed hit entity shrinking, rising and fading", () => {
  const start = entityDespawnMotion(0);
  const middle = entityDespawnMotion(0.5);
  const end = entityDespawnMotion(1);
  assert.equal(start.alpha, 1);
  assert.ok(middle.alpha < start.alpha);
  assert.ok(middle.lift > 0);
  assert.ok(middle.rotation > 0);
  assert.equal(end.alpha, 0);
  assert.equal(end.lift, 22);
  assert.throws(() => entityDespawnMotion(-0.1), /invalid_entity_despawn_progress/);
  assert.throws(() => entityDespawnMotion(1.1), /invalid_entity_despawn_progress/);
});

test("adds subtle deterministic horizontal swimming motion without server mutation", () => {
  const fish = { fish_id: "swimmer-7", x: 0.25, y: 0.4, vx: 0.03, vy: 0.01 };
  const first = fishHorizontalOffset(fish.fish_id, 40);
  assert.equal(first, fishHorizontalOffset(fish.fish_id, 40));
  assert.notEqual(first, fishHorizontalOffset(fish.fish_id, 41));
  assert.ok(Math.abs(first) <= 2.75);
  assert.deepEqual(fish, { fish_id: "swimmer-7", x: 0.25, y: 0.4, vx: 0.03, vy: 0.01 });
  assert.throws(() => fishHorizontalOffset("", 1), /invalid_fish_animation/);
});

test("small fish beat tails faster than large fish", () => {
  const small = Array.from({ length: 120 }, (_, frame) => fishTailSwing("size-tail", frame, 40, 0.02));
  const medium = Array.from({ length: 120 }, (_, frame) => fishTailSwing("size-tail", frame, 40, 0.05));
  const large = Array.from({ length: 120 }, (_, frame) => fishTailSwing("size-tail", frame, 40, 0.09));
  assert.notDeepEqual(small, medium);
  assert.notDeepEqual(medium, large);
  assert.ok(Math.abs(small[20]) <= 40 * 0.16);
  assert.throws(() => fishTailSwing("size-tail", 1, 40, 0), /invalid_fish_animation/);
});

test("shows a brief expanding and fading cannon muzzle flash", () => {
  const fresh = cannonMuzzleFlash(1000, 1000);
  const middle = cannonMuzzleFlash(1050, 1000);
  const expired = cannonMuzzleFlash(1105, 1000);
  assert.equal(fresh.alpha, 1);
  assert.equal(fresh.radius, 7);
  assert.ok(middle.alpha > 0 && middle.alpha < fresh.alpha);
  assert.ok(middle.radius > fresh.radius);
  assert.ok(fresh.rayOuter > fresh.rayInner);
  assert.ok(middle.rayOuter > fresh.rayOuter);
  assert.ok(fresh.coreRadius > middle.coreRadius);
  assert.ok(fresh.rayAlpha > 0);
  assert.deepEqual(expired, { alpha: 0, radius: 0 });
  assert.deepEqual(cannonMuzzleFlash(900, 1000), { alpha: 0, radius: 0 });
  assert.throws(() => cannonMuzzleFlash(-1, 0), /invalid_cannon_muzzle_flash_time/);
});

test("smooths cannon aiming with shortest-path angle interpolation", () => {
  const current = 3.1;
  const target = -3.1;
  const first = smoothCannonAngle(current, target, 0);
  const halfway = smoothCannonAngle(current, target, 65);
  const settled = smoothCannonAngle(current, target, 1000);
  assert.equal(first, current);
  assert.ok(halfway > current, "must rotate across the PI boundary, not through zero");
  assert.ok(Math.abs(Math.atan2(Math.sin(settled - target), Math.cos(settled - target))) < 0.001);
  assert.throws(() => smoothCannonAngle(0, 1, -1), /invalid_cannon_angle_smoothing/);
  assert.throws(() => smoothCannonAngle(0, 1, 1001), /invalid_cannon_angle_smoothing/);
});

test("creates a layered arcade hit burst that expands and fades", () => {
  const start = impactBurstMotion(0);
  const middle = impactBurstMotion(0.5);
  const end = impactBurstMotion(1);
  assert.ok(middle.outerRadius > start.outerRadius);
  assert.ok(middle.innerRadius > start.innerRadius);
  assert.ok(middle.outerAlpha < start.outerAlpha);
  assert.ok(middle.innerAlpha < start.innerAlpha);
  assert.equal(start.coreAlpha, 1);
  assert.equal(end.coreAlpha, 0);
  assert.equal(end.outerAlpha, 0);
  assert.throws(() => impactBurstMotion(-0.01), /invalid_impact_burst_progress/);
  assert.throws(() => impactBurstMotion(1.01), /invalid_impact_burst_progress/);
});

test("scales projectile travel time with target distance and clamps extremes", () => {
  const origin = { x: 200, y: 500 };
  const near = projectileTravelDuration(origin, { x: 210, y: 490 });
  const far = projectileTravelDuration(origin, { x: 200, y: 0 });
  assert.ok(near >= 120);
  assert.ok(far > near);
  assert.equal(projectileTravelDuration(origin, { x: 200, y: -5000 }), 420);
  assert.throws(() => projectileTravelDuration(origin, { x: 0, y: 0 }, 0), /invalid_projectile_travel/);
  assert.throws(() => projectileTravelDuration(origin, { x: 0, y: 0 }, 21), /invalid_projectile_travel/);
});


test("tracks a locked fish using its latest authoritative position", () => {
  const fish = new Map([["target-1", {
    fish_id: "target-1", kind: "golden_fish",
    x: 0.98, y: 0.4, vx: 0.1, vy: -0.05, radius: 0.04,
  }]]);
  assert.deepEqual(lockedAimPoint(fish, "target-1", 0.1), {
    x: 0.99, y: 0.395, fishId: "target-1", kind: "golden_fish",
  });
  assert.equal(lockedAimPoint(fish, "missing-target"), null);
  fish.delete("target-1");
  assert.equal(lockedAimPoint(fish, "target-1"), null);
  assert.equal(lockedAimPoint(fish, null), null);
  assert.throws(() => lockedAimPoint(fish, "x".repeat(65)), /invalid_locked_aim_target/);
  assert.throws(() => lockedAimPoint(fish, "target-1", 0.21), /invalid_locked_aim_target/);
});

test("animates a distinct bounded scorpion tail and stinger swing", () => {
  const normal = Array.from({ length: 180 }, (_, frame) =>
    scorpionStingerSwing("scorpion-a", frame));
  const strong = Array.from({ length: 180 }, (_, frame) =>
    scorpionStingerSwing("scorpion-a", frame, "strong_scorpion"));
  assert.equal(normal[20], scorpionStingerSwing("scorpion-a", 20));
  assert.ok(normal.every(value => Math.abs(value) <= 0.24));
  assert.ok(strong.every(value => Math.abs(value) <= 0.34));
  assert.notDeepEqual(normal, strong);
  assert.notDeepEqual(normal, Array.from({ length: 180 }, (_, frame) =>
    scorpionStingerSwing("scorpion-b", frame)));
  assert.throws(() => scorpionStingerSwing("", 0), /invalid_scorpion_animation/);
  assert.throws(() => scorpionStingerSwing("scorpion-a", -1), /invalid_scorpion_animation/);
  assert.throws(() => scorpionStingerSwing("scorpion-a", 1, "fish"), /invalid_scorpion_animation/);
});



test("gently separates same-species fish that are almost overlapping", () => {
  const fish = { fish_id: "crowded-a", kind: "fish", x: 0.5, y: 0.5 };
  const peer = { fish_id: "crowded-b", kind: "fish", x: 0.51, y: 0.5 };
  const motion = fishSchoolMotion(fish, [fish, peer], 40);
  assert.equal(motion.count, 1);
  assert.equal(motion.separated, 1);
  assert.ok(motion.x < 0, "fish should drift away from the nearby peer");
  assert.ok(Math.abs(motion.x) <= 2.85);
  assert.ok(Math.abs(motion.y) <= 2.75);
  assert.deepEqual(fish, { fish_id: "crowded-a", kind: "fish", x: 0.5, y: 0.5 });
});


test("animates colorful reef anemones with gentle deterministic sway", () => {
  const first = reefAnemoneMotion(2, 40);
  assert.deepEqual(first, reefAnemoneMotion(2, 40));
  assert.ok(first.height >= 18 && first.height <= 28);
  assert.ok(first.pulse >= 0.44 && first.pulse <= 1);
  assert.ok(Math.abs(first.sway) <= 5.5);
  assert.notDeepEqual(first, reefAnemoneMotion(2, 80));
  assert.throws(() => reefAnemoneMotion(6, 0), /invalid_reef_anemone_motion/);
  assert.throws(() => reefAnemoneMotion(0, -1), /invalid_reef_anemone_motion/);
});

test("adds deterministic drifting plankton specks through the water", () => {
  const first = ambientPlanktonPosition(7, 120, 800, 500);
  const repeated = ambientPlanktonPosition(7, 120, 800, 500);
  const later = ambientPlanktonPosition(7, 240, 800, 500);
  assert.deepEqual(first, repeated);
  assert.ok(first.x >= 0 && first.x < 800);
  assert.ok(first.y >= 0 && first.y < 500);
  assert.ok(first.alpha >= 0.08 && first.alpha <= 0.30);
  assert.ok(first.radius > 0);
  assert.notDeepEqual(first, later);
  assert.throws(() => ambientPlanktonPosition(32, 0, 800, 500), /invalid_ambient_plankton/);
  assert.throws(() => ambientPlanktonPosition(0, 0, 0, 500), /invalid_ambient_plankton/);
});

test("creates staggered expanding underwater hit ripples", () => {
  const first = impactWaterRipple(0.1, 0);
  const second = impactWaterRipple(0.1, 1);
  const expanded = impactWaterRipple(0.7, 0);
  assert.ok(first.alpha > 0);
  assert.equal(second.alpha, 0);
  assert.ok(expanded.radiusX > first.radiusX);
  assert.ok(expanded.radiusY > first.radiusY);
  assert.ok(expanded.alpha < first.alpha);
  assert.throws(() => impactWaterRipple(-0.1, 0), /invalid_impact_water_ripple/);
  assert.throws(() => impactWaterRipple(0.5, 3), /invalid_impact_water_ripple/);
});

test("scatters eight animated coin tokens for confirmed rewards", () => {
  const effect = { x: 0.5, y: 0.4, createdAt: 1234 };
  const start = rewardCoinPosition(effect, 0, 0);
  const middle = rewardCoinPosition(effect, 0, 0.5);
  const end = rewardCoinPosition(effect, 0, 1);
  assert.ok(middle.y < start.y);
  assert.ok(middle.alpha > end.alpha);
  assert.equal(end.alpha, 0);
  assert.notDeepEqual(
    rewardCoinPosition(effect, 0, 0.5),
    rewardCoinPosition(effect, 4, 0.5),
  );
  assert.throws(() => rewardCoinPosition(effect, 8, 0.5), /invalid_reward_coin_particle/);
  assert.throws(() => rewardCoinPosition(effect, 0, 1.1), /invalid_reward_coin_particle/);
});

test("animates a soft pulsing glow around travelling projectiles", () => {
  const start = projectileGlowMotion(0);
  const middle = projectileGlowMotion(0.5);
  const end = projectileGlowMotion(1);
  assert.ok(start.radius > 0 && middle.radius > 0 && end.radius > 0);
  assert.ok(start.alpha > 0);
  assert.ok(middle.alpha > 0);
  assert.equal(end.alpha, 0);
  assert.throws(() => projectileGlowMotion(-0.1), /invalid_projectile_glow_progress/);
  assert.throws(() => projectileGlowMotion(1.1), /invalid_projectile_glow_progress/);
});

test("gives travelling shots a bright, fading arcade comet tail", () => {
  const start = projectileCometMotion(0);
  const middle = projectileCometMotion(0.5);
  const end = projectileCometMotion(1);
  assert.ok(start.tailLength > middle.tailLength);
  assert.ok(start.alpha > middle.alpha);
  assert.ok(middle.alpha > end.alpha);
  assert.ok(start.width > end.width);
  assert.ok(start.spread >= 2.5 && start.spread <= 5);
  assert.deepEqual(middle, projectileCometMotion(0.5));
  assert.throws(() => projectileCometMotion(-0.01), /invalid_projectile_comet_progress/);
  assert.throws(() => projectileCometMotion(1.01), /invalid_projectile_comet_progress/);
});

test("adds subtle speed-aware wake trails behind swimming fish", () => {
  const slow = fishWakeMotion("fish-wake-a", 20, 0.02);
  const fast = fishWakeMotion("fish-wake-a", 20, 0.3);
  assert.deepEqual(slow, fishWakeMotion("fish-wake-a", 20, 0.02));
  assert.ok(fast.alpha > slow.alpha);
  assert.ok(fast.length > slow.length);
  assert.ok(fast.spread > slow.spread);
  assert.ok(slow.alpha > 0 && slow.alpha < 0.2);
  assert.throws(() => fishWakeMotion("", 0, 0.1), /invalid_fish_wake_motion/);
  assert.throws(() => fishWakeMotion("fish-a", -1, 0.1), /invalid_fish_wake_motion/);
  assert.throws(() => fishWakeMotion("fish-a", 0, 1.1), /invalid_fish_wake_motion/);
});

test("animates newly spawned fish with a short soft entrance", () => {
  const start = entitySpawnMotion(0);
  const middle = entitySpawnMotion(325);
  const complete = entitySpawnMotion(650);
  assert.equal(start.alpha, 0);
  assert.equal(start.offsetX, 0);
  assert.equal(start.offsetY, 24);
  assert.ok(start.scale >= 0.35);
  assert.ok(middle.alpha > 0 && middle.alpha < 1);
  assert.ok(middle.scale > 0.35);
  assert.equal(complete.alpha, 1);
  assert.equal(complete.complete, true);
  assert.equal(complete.lift, 0);
  assert.equal(complete.offsetX, 0);
  assert.equal(complete.offsetY, 0);
  const fromLeft = entitySpawnMotion(0, 650, 0.1, 0);
  const fromTop = entitySpawnMotion(0, 650, 0, 0.1);
  assert.equal(fromLeft.offsetX, -24);
  assert.equal(fromLeft.offsetY, 0);
  assert.equal(fromTop.offsetX, 0);
  assert.equal(fromTop.offsetY, -24);
  assert.throws(() => entitySpawnMotion(-1), /invalid_entity_spawn_time/);
  assert.throws(() => entitySpawnMotion(0, 100), /invalid_entity_spawn_time/);
  assert.throws(() => entitySpawnMotion(0, 650, 0.2, 0), /invalid_entity_spawn_time/);
});

test("animates underwater sunlight rays with gentle deterministic pulsing", () => {
  const first = underwaterLightRayMotion(2, 40, 800, 500);
  assert.deepEqual(first, underwaterLightRayMotion(2, 40, 800, 500));
  assert.ok(first.alpha >= 0.07 && first.alpha <= 0.14);
  assert.ok(first.width >= 54 && first.width <= 78);
  assert.ok(Math.abs(first.drift) <= 16);
  assert.notDeepEqual(first, underwaterLightRayMotion(2, 100, 800, 500));
  assert.throws(() => underwaterLightRayMotion(5, 0, 800, 500), /invalid_underwater_light_ray/);
  assert.throws(() => underwaterLightRayMotion(0, -1, 800, 500), /invalid_underwater_light_ray/);
  assert.throws(() => underwaterLightRayMotion(0, 0, 0, 500), /invalid_underwater_light_ray/);
});

test("renders deterministic subtle seabed sparkles within the arena", () => {
  const sparkle = seabedSparkleMotion(7, 42, 900, 600);
  assert.deepEqual(sparkle, seabedSparkleMotion(7, 42, 900, 600));
  assert.ok(sparkle.x >= 0 && sparkle.x < 900);
  assert.ok(sparkle.y >= 0 && sparkle.y <= 600);
  assert.ok(sparkle.radius >= 0.7 && sparkle.radius <= 1.8);
  assert.ok(sparkle.alpha >= 0.05 && sparkle.alpha <= 0.25);
  assert.notDeepEqual(sparkle, seabedSparkleMotion(7, 90, 900, 600));
  assert.throws(() => seabedSparkleMotion(16, 0, 900, 600), /invalid_seabed_sparkle/);
  assert.throws(() => seabedSparkleMotion(0, -1, 900, 600), /invalid_seabed_sparkle/);
  assert.throws(() => seabedSparkleMotion(0, 0, 0, 600), /invalid_seabed_sparkle/);
});

test("large fish use a longer, deeper entrance than small fish", () => {
  const smallStart = entitySpawnMotion(0, 650, 0.1, 0, 0.04);
  const largeStart = entitySpawnMotion(0, 950, 0.1, 0, 0.09);
  const smallMid = entitySpawnMotion(325, 650, 0.1, 0, 0.04);
  const largeMid = entitySpawnMotion(475, 950, 0.1, 0, 0.09);
  assert.equal(smallStart.offsetX, -24);
  assert.equal(largeStart.offsetX, -34);
  assert.ok(largeStart.scale < smallStart.scale);
  assert.ok(largeMid.alpha > 0 && largeMid.alpha < 1);
  assert.ok(smallMid.alpha > 0 && smallMid.alpha < 1);
  assert.equal(entitySpawnMotion(950, 950, 0, 0, 0.09).complete, true);
  assert.throws(() => entitySpawnMotion(0, 950, 0, 0, 0.21), /invalid_entity_spawn_time/);
});

test("reef branches sway and softly pulse with stable individual phases", () => {
  const first = reefBranchMotion(3, 48);
  assert.deepEqual(first, reefBranchMotion(3, 48));
  assert.ok(Math.abs(first.sway) <= 5.8);
  assert.ok(first.height >= 25 && first.height <= 48);
  assert.ok(first.pulse >= 0.76 && first.pulse <= 1);
  assert.notDeepEqual(first, reefBranchMotion(3, 110));
  assert.notEqual(first.sway, reefBranchMotion(4, 48).sway);
  assert.throws(() => reefBranchMotion(8, 0), /invalid_reef_branch_motion/);
  assert.throws(() => reefBranchMotion(0, -1), /invalid_reef_branch_motion/);
});


test("keeps fish positions continuous as they swim off-screen", () => {
  const [entering] = normalizeFishList([{
    fish_id: "entering-fish", x: -0.04, y: 0.5, vx: 0.02, vy: 0,
    radius: 0.04, reward: 5,
  }]);
  assert.equal(entering.x, -0.04);
  assert.deepEqual(fishDisplayPosition({
    fish_id: "leaving-fish", x: 0.98, y: 0.5, vx: 0.1, vy: 0, radius: 0.04,
  }, 0.2), { x: 1.0, y: 0.5 });
  assert.throws(() => normalizeFishList([{
    fish_id: "too-far", x: 1.13, y: 0.5, vx: 0, vy: 0,
    radius: 0.04, reward: 5,
  }]), /invalid_world_fish/);
});

test("renders one continuous fish position without opposite-edge copies", () => {
  assert.deepEqual(fishRenderPositions(4, 250, 32, 800, 500), [{ x: 4, y: 250 }]);
  assert.deepEqual(fishRenderPositions(796, 4, 32, 800, 500), [{ x: 796, y: 4 }]);
});
