import { connectFishWorld } from "./realtime_client.js";
import { createShotCommandClient } from "./shot_command_client.js";

export function createArcadeSoundController({ playTone, enabled = true } = {}) {
  if (typeof playTone !== "function" || typeof enabled !== "boolean") {
    throw new TypeError("invalid_arcade_sound_controller");
  }
  let soundEnabled = enabled;
  let closed = false;
  const play = (kind) => {
    if (!closed && soundEnabled) {
      try { playTone(kind); } catch { /* Sound must never interrupt gameplay. */ }
    }
  };
  return {
    isEnabled: () => soundEnabled && !closed,
    setEnabled(value) {
      if (typeof value !== "boolean") throw new TypeError("invalid_arcade_sound_state");
      soundEnabled = value;
      return soundEnabled;
    },
    playShot() { play("shot"); },
    playHit() { play("hit"); },
    close() { closed = true; },
  };
}

function createBrowserArcadeTone() {
  let audioContext = null;
  return (kind) => {
    const AudioContextClass = globalThis.AudioContext || globalThis.webkitAudioContext;
    if (!AudioContextClass) return;
    try {
      audioContext ||= new AudioContextClass();
      if (audioContext.state === "suspended") {
        audioContext.resume().catch(() => {});
      }
      const now = audioContext.currentTime;
      const oscillator = audioContext.createOscillator();
      const gain = audioContext.createGain();
      const shot = kind === "shot";
      oscillator.type = shot ? "square" : "triangle";
      oscillator.frequency.setValueAtTime(shot ? 520 : 760, now);
      oscillator.frequency.exponentialRampToValueAtTime(shot ? 180 : 1120, now + (shot ? 0.085 : 0.16));
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(shot ? 0.055 : 0.075, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + (shot ? 0.095 : 0.19));
      oscillator.connect(gain);
      gain.connect(audioContext.destination);
      oscillator.start(now);
      oscillator.stop(now + (shot ? 0.1 : 0.2));
    } catch {
      // Audio is optional; a browser audio restriction must not block a shot.
    }
  };
}

export function normalizeFishList(value) {
  if (!Array.isArray(value) || value.length > 24) {
    throw new TypeError("invalid_world_fish");
  }
  const seenIds = new Set();
  return value.map((fish) => {
    const allowedFields = new Set([
      "fish_id", "kind", "entity_type", "x", "y", "vx", "vy", "radius", "reward",
    ]);
    const fields = fish && typeof fish === "object" && !Array.isArray(fish)
      ? Object.keys(fish) : [];
    if (!fish || typeof fish !== "object" || Array.isArray(fish) ||
        fields.some((field) => !allowedFields.has(field)) ||
        ![7, 8].includes(fields.length) ||
        !["fish_id", "x", "y", "vx", "vy", "radius", "reward"].every((field) =>
          Object.hasOwn(fish, field)) ||
        (Object.hasOwn(fish, "kind") && Object.hasOwn(fish, "entity_type")) ||
        typeof fish.fish_id !== "string" || !fish.fish_id || fish.fish_id.length > 64 ||
        (fish.kind !== undefined && !entityKinds.has(fish.kind)) ||
        (fish.entity_type !== undefined && !entityKinds.has(fish.entity_type)) ||
        ![fish.x, fish.y, fish.vx, fish.vy, fish.radius, fish.reward].every(Number.isFinite) ||
        Math.abs(fish.vx) > 0.1 || Math.abs(fish.vy) > 0.1 ||
        fish.x < -0.12 || fish.x > 1.12 || fish.y < -0.12 || fish.y > 1.12 ||
        fish.radius <= 0 || fish.radius > 0.1 || fish.reward < 0 ||
        seenIds.has(fish.fish_id)) {
      throw new TypeError("invalid_world_fish");
    }
    const kind = fish.kind ?? fish.entity_type ?? "fish";
    const validReward = kind === "fish"
      ? Number.isSafeInteger(fish.reward) && fish.reward >= 1 && fish.reward <= 1000
      : kind === "golden_fish"
        ? fish.reward === 80
        : kind === "shark"
          ? Number.isSafeInteger(fish.reward) && fish.reward >= 30 && fish.reward <= 400
          : kind === "scorpion"
            ? fish.reward === 120
            : kind === "bomb"
              ? fish.reward === 780
              : fish.reward === 0;
    if (!validReward) throw new TypeError("invalid_world_fish_reward");
    seenIds.add(fish.fish_id);
    return { ...fish, kind };
  });
}

export function applyWorldEvent(fishMap, event) {
  if (!(fishMap instanceof Map) || !event || typeof event !== "object" ||
      Array.isArray(event) || Object.keys(event).length !== 2 ||
      !Object.hasOwn(event, "type") || !Object.hasOwn(event, "payload")) {
    throw new TypeError("invalid_world_event");
  }
  const payload = event.payload;
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new TypeError("invalid_world_event");
  }
  if (event.type === "fish_moved") {
    if (Object.keys(payload).length !== 2 ||
        !Object.hasOwn(payload, "dt") || !Object.hasOwn(payload, "moved_fish")) {
      throw new TypeError("invalid_world_event");
    }
    const { dt, moved_fish: movedFish } = payload;
    if (!Number.isFinite(dt) || dt <= 0 || dt > 1 ||
        !Number.isSafeInteger(movedFish) || movedFish < 0 || movedFish > 24 ||
        movedFish !== fishMap.size) {
      throw new TypeError("invalid_world_event");
    }
    const updates = [];
    for (const [id, fish] of fishMap) {
      if (!fish || typeof fish !== "object" || fish.fish_id !== id ||
          !Number.isFinite(fish.x) || fish.x < -0.12 || fish.x > 1.12 ||
          !Number.isFinite(fish.y) || fish.y < -0.12 || fish.y > 1.12 ||
          !Number.isFinite(fish.vx) || Math.abs(fish.vx) > 0.1 ||
          !Number.isFinite(fish.vy) || Math.abs(fish.vy) > 0.1) {
        throw new TypeError("invalid_world_event");
      }
      updates.push([fish, fish.x + fish.vx * dt, fish.y + fish.vy * dt]);
    }
    for (const [fish, x, y] of updates) {
      fish.x = x;
      fish.y = y;
    }
  } else if (event.type === "fish_removed") {
    if (Object.keys(payload).length !== 1 ||
        !Object.hasOwn(payload, "fish_ids") ||
        !Array.isArray(payload.fish_ids) || payload.fish_ids.length > 24 ||
        !payload.fish_ids.every((id) => typeof id === "string" && id && id.length <= 64) ||
        new Set(payload.fish_ids).size !== payload.fish_ids.length) {
      throw new TypeError("invalid_world_event");
    }
    for (const fishId of payload.fish_ids) fishMap.delete(fishId);
  } else if (event.type === "fish_spawned") {
    if (Object.keys(payload).length !== 1 || !Object.hasOwn(payload, "entities") ||
        !Array.isArray(payload.entities) || payload.entities.length < 1 ||
        payload.entities.length > 4) {
      throw new TypeError("invalid_world_event");
    }
    const spawned = normalizeFishList(payload.entities);
    for (const item of spawned) {
      if (fishMap.has(item.fish_id)) {
        throw new TypeError("duplicate_world_fish_id");
      }
    }
    if (fishMap.size + spawned.length > 24) {
      throw new TypeError("world_population_limit_exceeded");
    }
    for (const item of spawned) fishMap.set(item.fish_id, item);
  } else if (event.type === "shot_resolved") {
    if (Object.keys(payload).length !== 5 ||
        !["hit", "amount", "reward", "entity_type", "fish_id"].every((key) => Object.hasOwn(payload, key))) {
      throw new TypeError("invalid_world_event");
    }
    const { hit, amount, reward, entity_type: entityType, fish_id: fishId } = payload;
    if (typeof hit !== "boolean" ||
        !Number.isSafeInteger(amount) || amount < 1 || amount > 50 ||
        !Number.isSafeInteger(reward) || reward < 0 || reward > 15000) {
      throw new TypeError("invalid_world_event");
    }
    if (hit) {
      if (typeof fishId !== "string" || !fishId || fishId.length > 64 ||
          !entityKinds.has(entityType)) {
        throw new TypeError("invalid_world_event");
      }
      const validReward = entityType === "fish"
        ? reward >= 1 && reward <= 1000
        : entityType === "golden_fish"
          ? reward === 80
          : entityType === "shark"
            ? reward >= 30 && reward <= 400
            : entityType === "strong_scorpion"
              ? reward === amount * 300
              : entityType === "scorpion"
                ? reward === 120
                : entityType === "bomb"
                  ? reward === 780
                  : reward === 0;
      const targetFish = fishMap.get(fishId);
      const targetKind = targetFish?.kind ?? targetFish?.entity_type ?? "fish";
      if (!validReward || !targetFish || targetFish.fish_id !== fishId ||
          targetKind !== entityType ||
          (entityType === "strong_scorpion" ? targetFish.reward !== 0 : targetFish.reward !== reward)) {
        throw new TypeError("invalid_world_event");
      }
      fishMap.delete(fishId);
    } else if (fishId !== null || entityType !== null || reward !== 0) {
      throw new TypeError("invalid_world_event");
    }
  } else {
    throw new TypeError("unsupported_world_event");
  }
  return fishMap;
}

export function clampShotAmount(value) {
  const amount = Number(value);
  if (!Number.isInteger(amount)) throw new TypeError("invalid_shot_amount");
  return Math.max(1, Math.min(50, amount));
}

const entityKinds = new Set(["fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"]);
export function cannonMuzzleFlash(now, lastShotAt) {
  if (!Number.isFinite(now) || now < 0 ||
      !Number.isFinite(lastShotAt) || lastShotAt < 0) {
    throw new TypeError("invalid_cannon_muzzle_flash_time");
  }
  const elapsed = now - lastShotAt;
  if (elapsed < 0 || elapsed >= 105) return { alpha: 0, radius: 0 };
  const progress = elapsed / 105;
  const alpha = (1 - progress) * (1 - progress);
  return {
    alpha,
    radius: 7 + Math.sin(progress * Math.PI) * 10,
    rayInner: 4 + progress * 5,
    rayOuter: 13 + Math.sin(progress * Math.PI) * 13,
    coreRadius: 5 + (1 - progress) * 4,
    rayAlpha: alpha * (1 - progress * 0.35),
  };
}

export function aimReticleRadius(frame) {
  if (!Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_aim_reticle_frame");
  }
  return 10 + (Math.sin(frame * 0.12) + 1) * 2.5;
}

export function shouldRenderFrame(hidden, closed) {
  return hidden !== true && closed !== true;
}

export function scorpionStingerSwing(fishId, frame, kind = "scorpion") {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !["scorpion", "strong_scorpion"].includes(kind)) {
    throw new TypeError("invalid_scorpion_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  const amplitude = kind === "strong_scorpion" ? 0.34 : 0.24;
  return Math.sin(frame * 0.052 + phase) * amplitude;
}

export function scorpionClawSnap(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_scorpion_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  // Two quick pinches followed by a short pause.
  const cycle = (frame * 0.075 + phase) % (Math.PI * 2);
  return Math.pow(Math.max(0, Math.sin(cycle)), 5);
}

export function scorpionPounceMotion(fishId, frame, kind = "scorpion") {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !["scorpion", "strong_scorpion"].includes(kind)) {
    throw new TypeError("invalid_scorpion_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Scorpions make a short, low forward pounce; the stronger variant
  // travels farther and attacks more sharply.
  const cycle = (frame + seed % 132) % 156;
  const duration = kind === "strong_scorpion" ? 26 : 34;
  const pulse = Math.max(0, Math.sin((cycle / duration) * Math.PI));
  const eased = pulse * pulse * (3 - 2 * pulse);
  return { surge: eased, active: eased > 0.04 };
}

export function sharkThreatPulse(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_shark_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  return 0.5 + 0.5 * Math.sin(frame * 0.11 + phase);
}

export function sharkJawOpen(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_shark_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  // A restrained breathing/bite cycle keeps the mouth readable at small sizes.
  return 0.5 + 0.5 * Math.max(0, Math.sin(frame * 0.045 + phase));
}

export function sharkLungeMotion(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_shark_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // A short forward surge repeats with a different phase for each shark.
  const cycle = (frame + seed % 150) % 180;
  const pulse = Math.max(0, Math.sin((cycle / 36) * Math.PI));
  const eased = pulse * pulse * (3 - 2 * pulse);
  return { surge: eased, active: eased > 0.04 };
}

export function sharkFinSway(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_shark_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  return Math.sin(frame * 0.085 + (seed % 628) / 100) * 0.12;
}

export function entityAppearance(kind) {
  if (!entityKinds.has(kind)) throw new TypeError("invalid_entity_type");
  return { isHazard: kind === "shark" || kind === "scorpion" || kind === "strong_scorpion" || kind === "bomb" };
}

function drawArcadeHazard(ctx, kind, size, frame = 0) {
  if (!ctx || !Number.isFinite(size) || size <= 0) return;
  ctx.save();
  if (kind === "shark") {
    const gradient = ctx.createLinearGradient(0, -size * 0.3, 0, size * 0.3);
    gradient.addColorStop(0, "#c8f1f2");
    gradient.addColorStop(0.5, "#639eae");
    gradient.addColorStop(1, "#294f6b");
    ctx.fillStyle = gradient;
    ctx.strokeStyle = "#d7fbff";
    ctx.lineWidth = Math.max(1.5, size * 0.04);
    ctx.beginPath();
    ctx.moveTo(-size * 0.48, 0);
    ctx.quadraticCurveTo(-size * 0.12, -size * 0.34, size * 0.46, -size * 0.04);
    ctx.quadraticCurveTo(size * 0.55, 0, size * 0.46, size * 0.04);
    ctx.quadraticCurveTo(-size * 0.12, size * 0.3, -size * 0.48, 0);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#477c91";
    ctx.beginPath();
    ctx.moveTo(-size * 0.34, 0);
    ctx.lineTo(-size * 0.55, -size * 0.22);
    ctx.lineTo(-size * 0.52, 0);
    ctx.lineTo(-size * 0.55, size * 0.22);
    ctx.closePath();
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(-size * 0.05, -size * 0.22);
    ctx.lineTo(size * 0.08, -size * 0.48);
    ctx.lineTo(size * 0.2, -size * 0.16);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#102b42";
    ctx.beginPath();
    ctx.arc(size * 0.3, -size * 0.07, size * 0.025, 0, Math.PI * 2);
    ctx.fill();
  } else if (kind === "bomb") {
    const pulse = (Math.sin(frame * 0.22) + 1) / 2;
    const radius = size * 0.34;
    const gradient = ctx.createRadialGradient(-radius * 0.35, -radius * 0.4, radius * 0.08, 0, 0, radius);
    gradient.addColorStop(0, "#fff1bd");
    gradient.addColorStop(0.35, "#ffb45e");
    gradient.addColorStop(1, "#a92e22");
    ctx.fillStyle = gradient;
    ctx.strokeStyle = "#ffe0a0";
    ctx.lineWidth = Math.max(1.5, size * 0.055);
    ctx.beginPath();
    ctx.arc(0, 0, radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.strokeStyle = "#563a36";
    ctx.lineWidth = Math.max(2, size * 0.075);
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(radius * 0.35, -radius * 0.82);
    ctx.quadraticCurveTo(radius * 0.65, -radius * 1.25, radius * 0.95, -radius * 1.05);
    ctx.stroke();
    ctx.fillStyle = pulse > 0.5 ? "#fff6a8" : "#ff713d";
    ctx.shadowColor = "#ff8b42";
    ctx.shadowBlur = 5 + pulse * 12;
    ctx.beginPath();
    ctx.arc(radius * 0.96, -radius * 1.06, size * 0.055, 0, Math.PI * 2);
    ctx.fill();
  } else {
    const strong = kind === "strong_scorpion";
    const shell = ctx.createLinearGradient(0, -size * 0.34, 0, size * 0.34);
    shell.addColorStop(0, strong ? "#ffd0a1" : "#e6c4ff");
    shell.addColorStop(0.5, strong ? "#d65b42" : "#8955b6");
    shell.addColorStop(1, strong ? "#6c2331" : "#3f285f");
    ctx.fillStyle = shell;
    ctx.strokeStyle = strong ? "#ffcf9b" : "#e8d2ff";
    ctx.lineWidth = Math.max(1.5, size * 0.045);
    ctx.beginPath();
    ctx.ellipse(0, size * 0.04, size * 0.28, size * 0.34, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    for (let segment = 1; segment <= 3; segment += 1) {
      ctx.beginPath();
      ctx.ellipse(0, size * (0.1 + segment * 0.13), size * (0.22 - segment * 0.025), size * 0.095, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.fillStyle = "#fff0cf";
    ctx.beginPath();
    ctx.arc(-size * 0.1, -size * 0.08, size * 0.035, 0, Math.PI * 2);
    ctx.arc(size * 0.1, -size * 0.08, size * 0.035, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

export function fishVisualOffset(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  return Math.sin(frame * 0.055 + (seed % 628) / 100) * 3.5;
}

function appearanceIsSchoolEligible(kind) {
  return typeof kind === "string" && !["shark", "scorpion", "strong_scorpion", "bomb"].includes(kind);
}

export function fishSchoolMotion(fish, peers, frame) {
  if (!fish || typeof fish !== "object" || typeof fish.fish_id !== "string" ||
      !fish.fish_id || !Number.isFinite(fish.x) || !Number.isFinite(fish.y) ||
      typeof fish.kind !== "string" || !Array.isArray(peers) ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_school_motion");
  }
  // Limit each fish to its six nearest same-species neighbours. This keeps
  // dense shoals coherent without letting distant fish pull the whole school.
  const nearby = peers
    .filter((peer) =>
      peer && peer.fish_id !== fish.fish_id && peer.kind === fish.kind &&
      Number.isFinite(peer.x) && Number.isFinite(peer.y) &&
      Math.hypot(peer.x - fish.x, peer.y - fish.y) <= 0.18)
    .map((peer) => ({ peer, distance: Math.hypot(peer.x - fish.x, peer.y - fish.y) }))
    .sort((a, b) => a.distance - b.distance || a.peer.fish_id.localeCompare(b.peer.fish_id))
    .slice(0, 6)
    .map(({ peer, distance }) => ({ ...peer, schoolDistance: distance }));
  if (nearby.length === 0) return { x: 0, y: 0, count: 0 };
  // Closer neighbours have a little more influence on the shoal centre.
  const totalWeight = nearby.reduce((sum, peer) => sum + 1 / Math.max(0.025, peer.schoolDistance), 0);
  const centerX = nearby.reduce((sum, peer) =>
    sum + peer.x / Math.max(0.025, peer.schoolDistance), 0) / totalWeight;
  const centerY = nearby.reduce((sum, peer) =>
    sum + peer.y / Math.max(0.025, peer.schoolDistance), 0) / totalWeight;
  const count = nearby.length;
  // A small separation force prevents same-species fish from visually stacking.
  // This is render-only guidance; authoritative positions remain on the server.
  const close = nearby.filter((peer) => Math.hypot(peer.x - fish.x, peer.y - fish.y) < 0.065);
  const separation = close.reduce((force, peer) => {
    const dx = fish.x - peer.x;
    const dy = fish.y - peer.y;
    const distance = Math.max(0.0001, Math.hypot(dx, dy));
    force.x += (dx / distance) * (0.065 - distance) * 18;
    force.y += (dy / distance) * (0.065 - distance) * 18;
    return force;
  }, { x: 0, y: 0 });
  let seed = 0;
  for (let index = 0; index < fish.fish_id.length; index += 1) {
    seed = (seed * 31 + fish.fish_id.charCodeAt(index)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  // Every fish gets a slightly staggered, gentle shoal-dispersion pulse.
  // The pulse fades smoothly so the group naturally gathers again.
  const cycle = ((frame + seed % 90) % 420) / 420;
  const pulse = cycle > 0.34 && cycle < 0.48
    ? Math.sin(((cycle - 0.34) / 0.14) * Math.PI) ** 2
    : 0;
  const awayX = fish.x - centerX;
  const awayY = fish.y - centerY;
  const awayLength = Math.hypot(awayX, awayY);
  const fallbackAngle = phase + frame * 0.002;
  const splitX = awayLength > 0.0001 ? awayX / awayLength : Math.cos(fallbackAngle);
  const splitY = awayLength > 0.0001 ? awayY / awayLength : Math.sin(fallbackAngle);
  const cohesion = 1 - pulse * 0.72;
  return {
    x: Math.max(-2.85, Math.min(2.85,
      (centerX - fish.x) * 12 * cohesion + separation.x +
      splitX * pulse * 0.72 + Math.sin(frame * 0.035 + phase) * 0.45)),
    y: Math.max(-2.75, Math.min(2.75,
      (centerY - fish.y) * 12 * cohesion + separation.y +
      splitY * pulse * 0.72 + Math.cos(frame * 0.029 + phase) * 0.35)),
    count,
    separated: close.length,
    dispersion: pulse,
  };
}

export function fishTurnBank(currentAngle, targetAngle) {
  if (![currentAngle, targetAngle].every(Number.isFinite)) {
    throw new TypeError("invalid_fish_turn_bank");
  }
  const delta = Math.atan2(
    Math.sin(targetAngle - currentAngle),
    Math.cos(targetAngle - currentAngle),
  );
  return Math.max(-0.16, Math.min(0.16, delta * 0.32));
}

export function smoothFishHeading(currentAngle, targetAngle, blend = 0.18) {
  if (![currentAngle, targetAngle, blend].every(Number.isFinite) ||
      blend < 0 || blend > 1) {
    throw new TypeError("invalid_fish_heading_smoothing");
  }
  // Interpolate over the shortest angular path, including across -PI / PI.
  const delta = Math.atan2(
    Math.sin(targetAngle - currentAngle),
    Math.cos(targetAngle - currentAngle),
  );
  return currentAngle + delta * blend;
}

export function fishSchoolHeading(fish, peers) {
  if (!fish || typeof fish !== "object" || typeof fish.fish_id !== "string" ||
      !fish.fish_id || typeof fish.kind !== "string" ||
      ![fish.x, fish.y, fish.vx, fish.vy].every(Number.isFinite) ||
      !Array.isArray(peers)) {
    throw new TypeError("invalid_fish_school_heading");
  }
  const base = fishFacingAngle(fish.vx, fish.vy);
  const nearby = peers.filter((peer) =>
    peer && peer.fish_id !== fish.fish_id && peer.kind === fish.kind &&
    [peer.x, peer.y, peer.vx, peer.vy].every(Number.isFinite) &&
    Math.hypot(peer.x - fish.x, peer.y - fish.y) <= 0.18);
  if (!nearby.length) return base;
  // Average velocity vectors, avoiding angle-wrap errors near +/- PI.
  const vx = fish.vx + nearby.reduce((sum, peer) => sum + peer.vx, 0) / nearby.length;
  const vy = fish.vy + nearby.reduce((sum, peer) => sum + peer.vy, 0) / nearby.length;
  if (vx === 0 && vy === 0) return base;
  const schoolAngle = Math.atan2(vy, vx);
  const delta = Math.atan2(Math.sin(schoolAngle - base), Math.cos(schoolAngle - base));
  // Keep the authoritative heading dominant; this is a gentle visual alignment only.
  return base + Math.max(-0.22, Math.min(0.22, delta * 0.22));
}

export function fishCurrentDrift(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // A gentle two-axis current gives each fish a slightly different swimming path.
  const phase = (seed % 628) / 100;
  const speed = 0.014 + (seed % 5) * 0.002;
  return {
    x: Math.sin(frame * speed + phase) * (0.7 + (seed % 3) * 0.25),
    y: Math.cos(frame * speed * 0.73 + phase * 1.4) * (0.8 + (seed % 4) * 0.22),
  };
}

export function fishSpeciesSwimMotion(fishId, kind, radius, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !["fish", "golden_fish"].includes(kind) ||
      !Number.isFinite(radius) || radius <= 0 || radius > 0.2 ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_species_motion");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Small fish dart, ordinary fish weave, and golden fish glide in a
  // slower, wider, gently looping path so their movement feels distinctive.
  const size = radius < 0.035 ? "small" : radius >= 0.075 ? "large" : "medium";
  const phase = (seed % 628) / 100;
  if (kind === "golden_fish") {
    const orbit = frame * 0.021 + phase;
    return {
      x: Math.sin(orbit) * 2.35 + Math.sin(orbit * 0.43) * 0.7,
      y: Math.cos(orbit * 0.78) * 1.25 + Math.sin(orbit * 0.37) * 0.42,
      size: "golden",
      shimmer: 0.5 + 0.5 * Math.sin(frame * 0.095 + phase),
    };
  }
  const speed = size === "small" ? 0.082 : size === "large" ? 0.026 : 0.048;
  const amplitude = size === "small" ? 2.8 : size === "large" ? 1.35 : 2.0;
  return {
    x: Math.sin(frame * speed + phase) * amplitude,
    y: Math.cos(frame * speed * 0.71 + phase * 1.3) * amplitude * 0.58,
    size,
    shimmer: 0,
  };
}

export function fishDartMotion(fishId, radius, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(radius) || radius <= 0 || radius > 0.2 ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_dart_motion");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Tiny fish occasionally make a brief dart, then settle back into their glide.
  const cycle = (frame + seed % 170) % 170;
  const pulse = Math.max(0, Math.sin((cycle / 34) * Math.PI));
  // Smoothstep gives the dart a quick push and a softer return to the glide.
  const burst = pulse * pulse * (3 - 2 * pulse);
  const sizeFactor = radius < 0.035 ? 1 : radius < 0.075 ? 0.38 : 0.12;
  const direction = (seed % 2) ? 1 : -1;
  const verticalDirection = (seed % 3) ? -1 : 1;
  const intensity = burst * sizeFactor;
  return {
    x: direction * intensity * 2.4,
    y: verticalDirection * intensity * 0.8 +
      Math.sin(cycle * 0.19 + (seed % 31)) * intensity * 0.35,
    intensity,
    active: intensity > 0.02 && sizeFactor > 0.12,
  };
}

export function fishDartLean(motion) {
  if (!motion || ![motion.x, motion.y, motion.intensity].every(Number.isFinite) ||
      motion.intensity < 0 || motion.intensity > 1) {
    throw new TypeError("invalid_fish_dart_lean");
  }
  // A brief body bank makes a dart read as a turn, not just a position shift.
  return Math.max(-0.12, Math.min(0.12, motion.x * 0.05));
}

export function fishHorizontalOffset(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Gentle side-to-side swimming adds life without changing server coordinates.
  const frequency = 0.035 + (seed % 7) * 0.004;
  const phase = (seed % 628) / 100;
  return Math.sin(frame * frequency + phase) * (1.4 + (seed % 4) * 0.45);
}

export function fishEyeOpenness(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Stagger short blinks so nearby fish do not blink in unison.
  const cycle = (frame + seed % 240) % 240;
  const blinkDistance = Math.abs(cycle - 4);
  if (blinkDistance >= 4.5) return 1;
  return 0.16 + 0.84 * (blinkDistance / 4.5);
}

export function fishScaleShimmer(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // A slow, staggered glint gives each fish a subtle wet-scale sparkle.
  const phase = (seed % 628) / 100;
  return 0.18 + (Math.sin(frame * 0.045 + phase) + 1) * 0.19;
}

export function fishTailSwing(fishId, frame, fontSize, radius = 0.05) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(fontSize) || fontSize <= 0 ||
      !Number.isFinite(radius) || radius <= 0 || radius > 0.2) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Small fish beat their tails faster; large fish use slower, weightier strokes.
  const sizeFrequency = radius < 0.035 ? 1.32 : radius >= 0.075 ? 0.72 : 1;
  const frequency = (0.14 + (seed % 9) * 0.01) * sizeFrequency;
  const amplitude = 0.10 + ((seed >>> 4) % 7) * 0.01;
  const phase = (seed % 628) / 100;
  return Math.sin(frame * frequency + phase) * fontSize * amplitude;
}

export function fishBodyBob(fishId, frame, fontSize) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(fontSize) || fontSize <= 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // A restrained per-fish body bob adds buoyancy without changing game coordinates.
  const frequency = 0.075 + (seed % 5) * 0.006;
  const phase = (seed % 628) / 100;
  const amplitude = fontSize * (0.018 + ((seed >>> 3) % 4) * 0.006);
  return Math.sin(frame * frequency + phase) * amplitude;
}

export function fishBodyFlex(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // A gentle per-fish body undulation gives each sprite a distinct swimming rhythm.
  const frequency = 0.045 + (seed % 6) * 0.006;
  const phase = (seed % 628) / 100;
  const wave = Math.sin(frame * frequency + phase);
  return {
    scaleX: 1 + wave * (0.018 + (seed % 3) * 0.006),
    scaleY: 1 - wave * (0.014 + ((seed >>> 3) % 3) * 0.005),
  };
}

export function fishWakeMotion(fishId, frame, speed) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(speed) || speed < 0 || speed > 1) {
    throw new TypeError("invalid_fish_wake_motion");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  const pulse = 0.5 + (Math.sin(frame * 0.12 + phase) + 1) * 0.25;
  return {
    alpha: (0.08 + speed * 0.22) * pulse,
    length: 8 + speed * 18 + pulse * 5,
    spread: 2 + speed * 7 + pulse * 2,
  };
}

export function fishGillPulse(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Gentle, staggered gill movement suggests steady underwater breathing.
  const phase = (seed % 628) / 100;
  return 0.78 + (Math.sin(frame * 0.11 + phase) + 1) * 0.11;
}

export function fishBreathBubble(fishId, frame, fontSize) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(fontSize) || fontSize <= 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const cycle = (frame * 0.018 + (seed % 100) / 100) % 1;
  const visible = cycle < 0.62;
  return {
    visible,
    x: fontSize * (0.48 + cycle * 0.28),
    y: -fontSize * (0.12 + cycle * 0.72),
    radius: Math.max(1.1, fontSize * (0.018 + cycle * 0.018)),
    alpha: visible ? (1 - cycle / 0.62) * 0.58 : 0,
  };
}

export function fishMouthOpenness(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Small, staggered mouth movements make swimming fish feel alive.
  const phase = (seed % 628) / 100;
  return 0.12 + (Math.sin(frame * 0.085 + phase) + 1) * 0.19;
}

export function fishFinFlutter(fishId, frame, fontSize, radius = 0.05) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(fontSize) || fontSize <= 0 ||
      !Number.isFinite(radius) || radius <= 0 || radius > 0.2) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Small fish use quick fin strokes; large fish use slower, broader strokes.
  const sizeFrequency = radius < 0.035 ? 1.3 : radius >= 0.075 ? 0.74 : 1;
  const sizeAmplitude = radius < 0.035 ? 0.82 : radius >= 0.075 ? 1.12 : 1;
  const frequency = (0.19 + (seed % 7) * 0.012) * sizeFrequency;
  const phase = ((seed >>> 3) % 628) / 100;
  return Math.sin(frame * frequency + phase) * fontSize * 0.075 * sizeAmplitude;
}

export function fishMarkingStyle(fishId) {
  if (typeof fishId !== "string" || !fishId) {
    throw new TypeError("invalid_fish_markings");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const styles = ["spots", "stripes", "speckles", "plain"];
  return {
    pattern: styles[seed % styles.length],
    count: 2 + ((seed >>> 3) % 3),
    offset: ((seed >>> 6) % 100) / 100,
  };
}

export function fishColorPalette(fishId, kind = "fish") {
  if (typeof fishId !== "string" || !fishId ||
      !["fish", "golden_fish"].includes(kind)) {
    throw new TypeError("invalid_fish_palette");
  }
  if (kind === "golden_fish") {
    return { light: "#fff4a8", mid: "#ffc83d", dark: "#d98216",
      fin: "#f5a623", outline: "#fff0a8", detail: "rgba(126,73,8,.65)",
      mouth: "rgba(112,54,9,.82)" };
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const palettes = [
    ["#b9f5ff", "#36b9d0", "#08749e", "#168eae", "#d2faff", "rgba(2,67,91,.65)", "rgba(2,52,75,.82)"],
    ["#c9ffd6", "#42c879", "#087b56", "#15945e", "#e0ffe8", "rgba(8,75,47,.65)", "rgba(5,57,36,.82)"],
    ["#ffd6e8", "#e96aa5", "#963b78", "#c64d91", "#ffe6f1", "rgba(92,30,69,.65)", "rgba(72,24,54,.82)"],
    ["#dcd5ff", "#8875e8", "#493b9c", "#6c59c9", "#ece8ff", "rgba(48,35,105,.65)", "rgba(37,27,82,.82)"],
    ["#ffe2bd", "#ed9b52", "#a94f2d", "#cf713c", "#fff0d9", "rgba(102,48,22,.65)", "rgba(79,37,17,.82)"],
  ];
  const [light, mid, dark, fin, outline, detail, mouth] = palettes[seed % palettes.length];
  return { light, mid, dark, fin, outline, detail, mouth };
}

export function fishBodyProfile(fishId, kind = "fish") {
  if (typeof fishId !== "string" || !fishId ||
      !["fish", "golden_fish"].includes(kind)) {
    throw new TypeError("invalid_fish_body_profile");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const profiles = [
    { species: "reef", dorsalStyle: "rounded", length: 0.94, height: 0.88, tail: 0.92, tailFork: 0.66, dorsal: 1.12, pectoral: 0.92, bodyShape: "oval" },
    { species: "tuna", dorsalStyle: "twin", length: 1.08, height: 0.82, tail: 1.12, tailFork: 0.82, dorsal: 0.88, pectoral: 1.12, bodyShape: "slender" },
    { species: "angelfish", dorsalStyle: "sail", length: 0.88, height: 1.12, tail: 0.96, tailFork: 0.72, dorsal: 1.24, pectoral: 1.04, bodyShape: "deep" },
    { species: "butterflyfish", dorsalStyle: "spiny", length: 1.02, height: 1.04, tail: 1.08, tailFork: 0.88, dorsal: 0.96, pectoral: 0.84, bodyShape: "diamond" },
    { species: "puffer", dorsalStyle: "rounded", length: 0.98, height: 0.94, tail: 0.84, tailFork: 0.62, dorsal: 1.08, pectoral: 1.18, bodyShape: "round" },
  ];
  const profile = profiles[seed % profiles.length];
  // Golden fish keep a slightly fuller silhouette while retaining their own seed.
  return kind === "golden_fish"
    ? { ...profile, length: profile.length * 1.04, height: profile.height * 1.06, tail: profile.tail * 1.08 }
    : { ...profile };
}

export function fishVisualScale(fishId) {
  if (typeof fishId !== "string" || !fishId) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Stable per-entity size variation: visual only, never changes hit radius.
  return 0.88 + (seed % 25) / 100;
}

export function fishShadowProfile(fontSize, depth) {
  if (!Number.isFinite(fontSize) || fontSize <= 0 ||
      !Number.isFinite(depth)) {
    throw new TypeError("invalid_fish_shadow_profile");
  }
  const layer = Math.max(0, Math.min(1, depth));
  return {
    y: fontSize * (0.31 + layer * 0.055),
    radiusX: fontSize * (0.27 + layer * 0.055),
    radiusY: fontSize * (0.075 + layer * 0.012),
    blur: fontSize * (0.11 + layer * 0.045),
    offsetY: fontSize * (0.018 + layer * 0.012),
    alpha: 0.10 + layer * 0.09,
  };
}

export function fishDepthProfile(fishId, normalizedY) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(normalizedY)) {
    throw new TypeError("invalid_fish_depth_profile");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  // Higher on screen reads as farther away; lower reads as closer.
  const depth = Math.max(0, Math.min(1, normalizedY));
  const stableJitter = ((seed % 101) - 50) * 0.00004;
  return {
    depth,
    scale: 0.84 + depth * 0.24,
    alpha: 0.86 + depth * 0.14,
    sortKey: depth + stableJitter,
  };
}

export function entityVisualScale(kind, fishId) {
  if (!entityKinds.has(kind) || typeof fishId !== "string" || !fishId) {
    throw new TypeError("invalid_entity_visual_scale");
  }
  const base = fishVisualScale(fishId);
  const classScale = {
    fish: 1,
    golden_fish: 1.12,
    shark: 1.22,
    scorpion: 0.96,
    strong_scorpion: 1.14,
    bomb: 0.92,
  }[kind];
  // Distinct silhouettes are cosmetic only; authoritative hit radii stay unchanged.
  return base * classScale;
}

export function hazardMotion(kind, fishId, frame) {
  if (!["shark", "scorpion", "strong_scorpion", "bomb"].includes(kind) ||
      typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_hazard_motion");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  const pulse = (Math.sin(frame * (kind === "bomb" ? 0.22 : 0.09) + phase) + 1) / 2;
  const rotationAmplitude = kind === "shark" ? 0.075
    : kind === "strong_scorpion" ? 0.055
      : kind === "scorpion" ? 0.035 : 0;
  return {
    rotation: Math.sin(frame * 0.08 + phase) * rotationAmplitude,
    pulse: kind === "bomb" || kind === "strong_scorpion" ? pulse : 0,
  };
}

export function findAimTarget(fishMap, aim, elapsedSeconds = 0) {
  if (!(fishMap instanceof Map) || !aim ||
      ![aim.x, aim.y, elapsedSeconds].every(Number.isFinite) ||
      aim.x < 0 || aim.x > 1 || aim.y < 0 || aim.y > 1 ||
      elapsedSeconds < 0 || elapsedSeconds > 0.2) {
    throw new TypeError("invalid_aim_target");
  }
  let nearest = null;
  for (const fish of fishMap.values()) {
    if (!fish || ![fish.x, fish.y, fish.vx, fish.vy, fish.radius].every(Number.isFinite) ||
        fish.radius <= 0) continue;
    const position = fishDisplayPosition(fish, elapsedSeconds);
    const dx = Math.abs(position.x - aim.x);
    const dy = Math.abs(position.y - aim.y);
    const distance = Math.hypot(dx, dy);
    if (distance <= fish.radius && (!nearest || distance < nearest.distance)) {
      nearest = { fishId: fish.fish_id, kind: fish.kind, distance, radius: fish.radius };
    }
  }
  return nearest;
}

export function lockedAimPoint(fishMap, fishId, elapsedSeconds = 0) {
  if (!(fishMap instanceof Map) ||
      (fishId !== null && (typeof fishId !== "string" || !fishId || fishId.length > 64)) ||
      !Number.isFinite(elapsedSeconds) || elapsedSeconds < 0 || elapsedSeconds > 0.2) {
    throw new TypeError("invalid_locked_aim_target");
  }
  if (fishId === null) return null;
  const fish = fishMap.get(fishId);
  if (!fish || fish.fish_id !== fishId ||
      ![fish.x, fish.y, fish.vx, fish.vy, fish.radius].every(Number.isFinite) ||
      fish.radius <= 0) return null;
  const position = fishDisplayPosition(fish, elapsedSeconds);
  return { x: position.x, y: position.y, fishId, kind: fish.kind ?? fish.entity_type ?? "fish" };
}

export function assistedAimPoint(fishMap, aim, elapsedSeconds = 0) {
  const target = findAimTarget(fishMap, aim, elapsedSeconds);
  if (!target) return { x: aim.x, y: aim.y, fishId: null };
  const fish = fishMap.get(target.fishId);
  const position = fishDisplayPosition(fish, elapsedSeconds);
  return { x: position.x, y: position.y, fishId: target.fishId };
}

export function fishDisplayPosition(fish, elapsedSeconds) {
  if (!fish || ![fish.x, fish.y, fish.vx, fish.vy, elapsedSeconds].every(Number.isFinite) ||
      fish.x < -0.12 || fish.x > 1.12 || fish.y < -0.12 || fish.y > 1.12 ||
      elapsedSeconds < 0 || elapsedSeconds > 0.2) {
    throw new TypeError("invalid_fish_display_position");
  }
  // Render-only extrapolation smooths movement between authoritative server ticks.
  // Coordinates stay continuous beyond the ocean edge until the server removes
  // the entity; never teleport a fish to the opposite side of the screen.
  return {
    x: fish.x + fish.vx * elapsedSeconds,
    y: fish.y + fish.vy * elapsedSeconds,
  };
}

export function fishSwimSway(fishId, frame) {
  if (typeof fishId !== "string" || !fishId ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_fish_animation");
  }
  let seed = 0;
  for (let i = 0; i < fishId.length; i += 1) {
    seed = (seed * 31 + fishId.charCodeAt(i)) >>> 0;
  }
  const phase = (seed % 628) / 100;
  const frequency = 0.035 + (seed % 5) * 0.004;
  // Keep the heading change subtle so the server's swimming direction stays clear.
  return Math.sin(frame * frequency + phase) * 0.055;
}

export function fishFacingAngle(vx, vy) {
  if (![vx, vy].every(Number.isFinite)) {
    throw new TypeError("invalid_fish_direction");
  }
  // Stationary entities keep a neutral horizontal orientation.
  return vx === 0 && vy === 0 ? 0 : Math.atan2(vy, vx);
}

export function fishRenderPositions(x, y, margin, width, height) {
  if (![x, y, margin, width, height].every(Number.isFinite) ||
      margin < 0 || width <= 0 || height <= 0) {
    throw new TypeError("invalid_fish_render_position");
  }
  // One physical fish has one continuous position. The canvas clips it
  // naturally as it swims out; no mirrored copies appear at opposite edges.
  return [{ x, y }];
}

export function goldenFishAura(frame, fontSize) {
  if (!Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(fontSize) || fontSize <= 0) {
    throw new TypeError("invalid_golden_fish_aura");
  }
  const pulse = (Math.sin(frame * 0.075) + 1) / 2;
  return {
    radius: fontSize * (0.72 + pulse * 0.12),
    alpha: 0.18 + pulse * 0.2,
  };
}

export function ambientBubblePosition(index, frame, width, height) {
  if (!Number.isInteger(index) || index < 0 || index >= 18 ||
      ![frame, width, height].every(Number.isFinite) ||
      frame < 0 || width <= 0 || height <= 0) {
    throw new TypeError("invalid_ambient_bubble");
  }
  const travel = (index * 47 + frame * (0.32 + (index % 4) * 0.06)) % (height + 28);
  const baseX = (index * 83 + 31) % width;
  return {
    x: (baseX + Math.sin(frame * 0.018 + index * 1.7) * (5 + index % 5) + width) % width,
    y: height + 14 - travel,
    radius: 1.5 + (index % 3) * 0.9,
  };
}

export function ambientPlanktonPosition(index, frame, width, height) {
  if (!Number.isInteger(index) || index < 0 || index >= 32 ||
      !Number.isFinite(frame) || frame < 0 ||
      !Number.isFinite(width) || width <= 0 ||
      !Number.isFinite(height) || height <= 0) {
    throw new TypeError("invalid_ambient_plankton");
  }
  const seed = (index * 127.1 + 19.19) % 1;
  const phase = index * 1.73;
  const x = ((seed * width + Math.sin(frame * 0.009 + phase) * 18) % width + width) % width;
  const y = ((index * height / 32 - frame * (0.12 + (index % 4) * 0.035)) % height + height) % height;
  const pulse = 0.5 + 0.5 * Math.sin(frame * 0.045 + phase);
  return {
    x,
    y,
    radius: 0.7 + (index % 3) * 0.35,
    alpha: 0.08 + pulse * 0.22,
  };
}

export function reefBranchMotion(index, frame) {
  if (!Number.isInteger(index) || index < 0 || index >= 8 ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_reef_branch_motion");
  }
  const phase = index * 1.7;
  const sway = Math.sin(frame * 0.025 + phase) * (4.2 + (index % 3) * 0.8);
  return {
    sway,
    height: 25 + ((index * 17 + Math.floor(index / 4) * 11) % 24),
    pulse: 0.88 + 0.12 * Math.sin(frame * 0.04 + phase),
  };
}

export function reefAnemoneMotion(index, frame) {
  if (!Number.isInteger(index) || index < 0 || index >= 6 ||
      !Number.isFinite(frame) || frame < 0) {
    throw new TypeError("invalid_reef_anemone_motion");
  }
  const phase = index * 1.31;
  return {
    sway: Math.sin(frame * 0.032 + phase) * (2.5 + (index % 3)),
    pulse: 0.72 + 0.28 * Math.sin(frame * 0.055 + phase),
    height: 18 + (index % 3) * 5,
  };
}

export function seabedSparkleMotion(index, frame, width, height) {
  if (!Number.isInteger(index) || index < 0 || index >= 16 ||
      ![frame, width, height].every(Number.isFinite) ||
      frame < 0 || width <= 0 || height <= 0) {
    throw new TypeError("invalid_seabed_sparkle");
  }
  const phase = index * 2.17;
  const pulse = 0.5 + 0.5 * Math.sin(frame * 0.07 + phase);
  return {
    x: ((index * 71 + Math.sin(frame * 0.012 + phase) * 7) % width + width) % width,
    y: height - 8 - (index % 4) * 5 + Math.sin(frame * 0.025 + phase) * 1.8,
    radius: 0.7 + pulse * 1.1,
    alpha: 0.05 + pulse * 0.2,
  };
}

export function underwaterLightRayMotion(index, frame, width, height) {
  if (!Number.isInteger(index) || index < 0 || index >= 5 ||
      ![frame, width, height].every(Number.isFinite) ||
      frame < 0 || width <= 0 || height <= 0) {
    throw new TypeError("invalid_underwater_light_ray");
  }
  const phase = index * 1.47;
  const pulse = 0.5 + 0.5 * Math.sin(frame * 0.018 + phase);
  return {
    alpha: 0.07 + pulse * 0.07,
    width: 54 + pulse * 24,
    drift: Math.sin(frame * 0.009 + phase) * 16,
  };
}

export function waterLightBloomMotion(index, frame, width, height) {
  if (!Number.isInteger(index) || index < 0 || index >= 4 ||
      ![frame, width, height].every(Number.isFinite) ||
      frame < 0 || width <= 0 || height <= 0) {
    throw new TypeError("invalid_water_light_bloom");
  }
  const phase = index * 1.91;
  const pulse = 0.5 + 0.5 * Math.sin(frame * 0.014 + phase);
  const baseX = width * (0.16 + index * 0.225);
  return {
    x: baseX + Math.sin(frame * 0.008 + phase) * width * 0.035,
    y: height * (0.08 + (index % 2) * 0.13),
    radius: Math.min(width, height) * (0.22 + pulse * 0.035),
    alpha: 0.025 + pulse * 0.025,
  };
}

export function waterCausticPatch(index, frame, width, height) {
  if (!Number.isInteger(index) || index < 0 || index >= 10 ||
      ![frame, width, height].every(Number.isFinite) ||
      frame < 0 || width <= 0 || height <= 0) {
    throw new TypeError("invalid_water_caustic");
  }
  const phase = index * 1.83;
  const drift = frame * (0.12 + (index % 3) * 0.035);
  return {
    x: (index * 137 + Math.sin(frame * 0.012 + phase) * 24 + drift) % width,
    y: height * (0.08 + (index % 5) * 0.105) +
      Math.sin(frame * 0.019 + phase) * 8,
    radiusX: 12 + (index % 4) * 5,
    radiusY: 2.2 + (index % 3) * 0.8,
    rotation: Math.sin(frame * 0.01 + phase) * 0.18,
    alpha: 0.07 + (Math.sin(frame * 0.045 + phase) + 1) * 0.045,
  };
}

export function impactShakeOffset(now, impactAt) {
  if (![now, impactAt].every(Number.isFinite) || now < 0 || impactAt < 0) {
    throw new TypeError("invalid_impact_shake");
  }
  const elapsed = now - impactAt;
  if (elapsed < 0 || elapsed >= 180) return { x: 0, y: 0 };
  const decay = 1 - elapsed / 180;
  return {
    x: Math.sin(elapsed * 0.09) * 4 * decay,
    y: Math.cos(elapsed * 0.11) * 2.5 * decay,
  };
}

export function smoothCannonAngle(current, target, deltaMs) {
  if (![current, target, deltaMs].every(Number.isFinite) || deltaMs < 0 || deltaMs > 1000) {
    throw new TypeError("invalid_cannon_angle_smoothing");
  }
  // Follow the shortest path across the -PI / PI boundary and remain
  // frame-rate independent by using elapsed milliseconds.
  const difference = Math.atan2(Math.sin(target - current), Math.cos(target - current));
  const blend = 1 - Math.exp(-deltaMs / 65);
  return current + difference * blend;
}

export function cannonRecoil(now, firedAt) {
  if (![now, firedAt].every(Number.isFinite) || now < 0 || firedAt < 0 || now < firedAt) {
    throw new TypeError("invalid_cannon_recoil");
  }
  const progress = Math.min(1, (now - firedAt) / 120);
  return 8 * (1 - progress) ** 2;
}

export function projectileTravelDuration(origin, target, speed = 2.2) {
  if (!origin || !target ||
      ![origin.x, origin.y, target.x, target.y, speed].every(Number.isFinite) ||
      speed <= 0 || speed > 20) {
    throw new TypeError("invalid_projectile_travel");
  }
  const distance = Math.hypot(target.x - origin.x, target.y - origin.y);
  return Math.max(120, Math.min(420, distance / speed));
}

export function projectileMuzzleOrigin(cannon, angle, muzzleLength = 36) {
  if (!cannon || ![cannon.x, cannon.y, angle, muzzleLength].every(Number.isFinite) ||
      muzzleLength < 0 || muzzleLength > 120) {
    throw new TypeError("invalid_projectile_muzzle_origin");
  }
  return {
    x: cannon.x + Math.cos(angle) * muzzleLength,
    y: cannon.y + Math.sin(angle) * muzzleLength,
  };
}

export function projectileGlowMotion(progress) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_projectile_glow_progress");
  }
  const pulse = 0.5 + Math.sin(progress * Math.PI * 8) * 0.5;
  return {
    radius: 5 + pulse * 3 + (1 - progress) * 2,
    alpha: (1 - progress) * (0.28 + pulse * 0.22),
  };
}

export function projectileCometMotion(progress) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_projectile_comet_progress");
  }
  const fade = 1 - progress;
  const pulse = 0.5 + Math.sin(progress * Math.PI * 10) * 0.5;
  return {
    tailLength: 18 + fade * 18 + pulse * 5,
    spread: 2.5 + pulse * 2.5,
    alpha: fade * (0.38 + pulse * 0.32),
    width: 1.2 + fade * 1.8,
  };
}

export function projectilePoint(origin, target, progress) {
  if (!origin || !target ||
      ![origin.x, origin.y, target.x, target.y, progress].every(Number.isFinite) ||
      progress < 0 || progress > 1) {
    throw new TypeError("invalid_projectile");
  }
  return {
    x: origin.x + (target.x - origin.x) * progress,
    y: origin.y + (target.y - origin.y) * progress,
  };
}

export function balanceRetryDelay(attempt) {
  if (!Number.isInteger(attempt) || attempt < 1 || attempt > 4) {
    throw new TypeError("invalid_balance_retry_attempt");
  }
  return Math.min(8000, 1000 * (2 ** (attempt - 1)));
}

export function shouldRefreshBalanceOnConnection(hasConnectedOnce, balanceReady) {
  if (typeof hasConnectedOnce !== "boolean" || typeof balanceReady !== "boolean") {
    throw new TypeError("invalid_balance_connection_state");
  }
  // Refresh on every reconnect, and also on the first successful connection
  // if the initial private balance request has not completed yet.
  return hasConnectedOnce || !balanceReady;
}

export function worldEventErrorMessage(accountRestricted) {
  return accountRestricted ? null : "A world update could not be applied.";
}

export function balanceErrorMessage(error) {
  if (error?.code === "telegram_auth_required") {
    return "Please reopen the game inside Telegram.";
  }
  if (error?.code === "player_account_not_initialized") {
    return "Your game account has not been created yet. Please contact the game administrator.";
  }
  return "Balance is temporarily unavailable. Retrying…";
}

export function shotErrorMessage(error) {
  if (error?.code === "player_banned") {
    return "This player account is restricted. Shooting is disabled.";
  }
  if (error?.code === "telegram_auth_required") {
    return "Please reopen the game inside Telegram.";
  }
  return "Shot service is temporarily unavailable.";
}

export function shotResultMessage(result) {
  if (!result || typeof result !== "object") return "Shot result unavailable.";
  if (!result.ok) {
    if (result.error === "player_banned") {
      return "This player account is restricted. Shooting is disabled.";
    }
    return result.error === "insufficient_virtual_coins"
      ? "Not enough virtual coins."
      : "Shot was not accepted.";
  }
  if (!result.hit) return "Shot fired — no fish hit.";
  if (result.entity_type === "shark") return "Shark defeated! +" + result.reward + " virtual coins";
  if (result.entity_type === "strong_scorpion") {
    if (!Number.isSafeInteger(result.reward) || result.reward < 300 || result.reward > 15000 ||
        result.reward % 300 !== 0) return "Shot result unavailable.";
    return "Strong scorpion defeated! +" + result.reward + " virtual coins";
  }
  if (result.entity_type === "scorpion") return result.reward === 120
    ? "Scorpion defeated! +120 virtual coins" : "Shot result unavailable.";
  if (result.entity_type === "bomb") return result.reward === 780
    ? "Bomb cleared! +780 virtual coins" : "Shot result unavailable.";
  if (result.entity_type === "golden_fish") return `Golden fish! +${result.reward} virtual coins`;
  return `Hit! +${result.reward} virtual coins`;
}

export function createShotFeedbackEffect(result, x, y, createdAt) {
  if (!result || typeof result !== "object" ||
      ![x, y, createdAt].every(Number.isFinite) ||
      x < 0 || x > 1 || y < 0 || y > 1 || createdAt < 0) {
    throw new TypeError("invalid_shot_feedback");
  }
  if (!result.ok) return { label: "NOT ACCEPTED", tone: "warning", impact: false, x, y, createdAt };
  if (!result.hit) return { label: "MISS", tone: "muted", impact: false, x, y, createdAt };
  if (result.entity_type === "shark") {
    if (!Number.isSafeInteger(result.reward) || result.reward < 30 || result.reward > 400) {
      throw new TypeError("invalid_shot_feedback");
    }
    return { label: "SHARK +" + result.reward, tone: "shark", impact: true, x, y, createdAt };
  }
  if (result.entity_type === "strong_scorpion") {
    if (!Number.isSafeInteger(result.reward) || result.reward < 300 || result.reward > 15000 ||
        result.reward % 300 !== 0) throw new TypeError("invalid_shot_feedback");
    return { label: "STRONG SCORPION +" + result.reward, tone: "scorpion", impact: true, x, y, createdAt };
  }
  if (result.entity_type === "scorpion" || result.entity_type === "bomb") {
    const expectedReward = result.entity_type === "scorpion" ? 120 : 780;
    if (result.reward !== expectedReward) throw new TypeError("invalid_shot_feedback");
    const hazardLabels = { scorpion: "SCORPION +120", bomb: "BOMB +780" };
    return { label: hazardLabels[result.entity_type], tone: result.entity_type, impact: true, x, y, createdAt };
  }
  if (!Number.isSafeInteger(result.reward) || result.reward < 0) {
    throw new TypeError("invalid_shot_feedback");
  }
  return {
    label: result.entity_type === "golden_fish" ? `GOLDEN +${result.reward}` : `+${result.reward}`,
    tone: result.entity_type === "golden_fish" ? "gold" : "reward",
    impact: true,
    x, y, createdAt,
  };
}

export function createWorldShotFeedback(event, fishMap, createdAt) {
  if (!event || event.type !== "shot_resolved" ||
      !(fishMap instanceof Map) || !Number.isFinite(createdAt) || createdAt < 0) {
    throw new TypeError("invalid_world_shot_feedback");
  }
  const payload = event.payload;
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new TypeError("invalid_world_shot_feedback");
  }
  if (payload.hit !== true) return null;
  const fish = fishMap.get(payload.fish_id);
  if (!fish || !Number.isFinite(fish.x) || !Number.isFinite(fish.y)) return null;
  const effect = createShotFeedbackEffect({
    ok: true,
    hit: true,
    entity_type: payload.entity_type,
    reward: payload.reward,
  }, fish.x, fish.y, createdAt);
  return {
    ...effect,
    entityKind: fish.kind,
    entityRadius: fish.radius,
    rewardAmount: payload.reward,
  };
}

export function entitySpawnMotion(elapsedMs, durationMs = 650, vx = 0, vy = 0, radius = 0.05) {
  if (!Number.isFinite(elapsedMs) || elapsedMs < 0 ||
      !Number.isFinite(durationMs) || durationMs < 200 || durationMs > 2000 ||
      !Number.isFinite(vx) || !Number.isFinite(vy) || Math.abs(vx) > 0.1 || Math.abs(vy) > 0.1 ||
      !Number.isFinite(radius) || radius < 0 || radius > 0.2) {
    throw new TypeError("invalid_entity_spawn_time");
  }
  const progress = Math.min(1, elapsedMs / durationMs);
  // Larger entities take a little longer to settle; all entities enter from
  // just behind their travel direction instead of popping into view.
  const settle = 1 - Math.exp(-7 * progress) * Math.cos(progress * Math.PI * 2.2);
  const speed = Math.hypot(vx, vy);
  const directionX = speed > 0 && vx !== 0 ? vx / speed : 0;
  const directionY = speed > 0 && vy !== 0 ? vy / speed : (speed > 0 ? 0 : -1);
  const isLarge = radius >= 0.075;
  const travelOffset = (isLarge ? 34 : 24) * (1 - progress);
  return {
    alpha: Math.min(1, progress * 1.8),
    scale: Math.max(isLarge ? 0.22 : 0.35, Math.min(1.12, (isLarge ? 0.22 : 0.35) + settle * (isLarge ? 0.78 : 0.65))),
    offsetX: Object.is(-directionX * travelOffset, -0) ? 0 : -directionX * travelOffset,
    offsetY: Object.is(-directionY * travelOffset, -0) ? 0 : -directionY * travelOffset,
    lift: (1 - progress) * 9,
    complete: progress >= 1,
  };
}

export function entityDespawnMotion(progress) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_entity_despawn_progress");
  }
  const remaining = 1 - progress;
  const impactPulse = Math.sin(progress * Math.PI * 4) * Math.exp(-progress * 4);
  const scale = 0.35 + remaining * 0.9;
  return {
    scale,
    scaleX: scale * (1 + impactPulse * 0.18),
    scaleY: scale * (1 - impactPulse * 0.18),
    alpha: remaining * remaining,
    lift: progress * 22,
    rotation: progress * Math.PI * 0.7,
  };
}

export function coinCounterValue(start, end, progress) {
  if (![start, end, progress].every(Number.isFinite) ||
      !Number.isSafeInteger(start) || !Number.isSafeInteger(end) ||
      start < 0 || end < 0 || progress < 0 || progress > 1) {
    throw new TypeError("invalid_coin_counter_value");
  }
  const eased = 1 - Math.pow(1 - progress, 3);
  return Math.round(start + (end - start) * eased);
}

export function rewardPopupMotion(progress) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_reward_popup_progress");
  }
  const eased = 1 - Math.pow(1 - progress, 2);
  return {
    lift: eased * 52,
    alpha: Math.pow(1 - progress, 1.35),
    scale: 0.78 + 0.32 * (1 - Math.exp(-8 * progress) * Math.cos(12 * progress)),
  };
}

export function bombExplosionMotion(progress) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_bomb_explosion_progress");
  }
  const eased = 1 - Math.pow(1 - progress, 2);
  return {
    radius: 12 + eased * 64,
    innerRadius: 5 + eased * 28,
    rayInner: 7 + eased * 24,
    rayOuter: 14 + eased * 82,
    smokeRadius: 4 + eased * 48,
    coreRadius: 3 + (1 - progress) * 15,
    alpha: Math.pow(1 - progress, 1.25),
    smokeAlpha: Math.pow(1 - progress, 1.7) * 0.34,
    flashAlpha: Math.max(0, 1 - progress * 4),
    ringWidth: 2 + (1 - progress) * 4,
  };
}

export function impactColorForEntity(kind) {
  const palette = {
    fish: "#b8ffd0",
    golden_fish: "#ffe08a",
    shark: "#70eaff",
    scorpion: "#d9a0ff",
    strong_scorpion: "#ff79d1",
    bomb: "#ff9b55",
  };
  if (!Object.prototype.hasOwnProperty.call(palette, kind)) {
    throw new TypeError("invalid_impact_entity_kind");
  }
  return palette[kind];
}

export function impactWaterRipple(progress, ringIndex) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1 ||
      !Number.isInteger(ringIndex) || ringIndex < 0 || ringIndex >= 3) {
    throw new TypeError("invalid_impact_water_ripple");
  }
  const delay = ringIndex * 0.16;
  const localProgress = Math.max(0, Math.min(1, (progress - delay) / (1 - delay)));
  const eased = 1 - Math.pow(1 - localProgress, 2);
  return {
    radiusX: 12 + eased * (34 + ringIndex * 8),
    radiusY: 4 + eased * (10 + ringIndex * 2),
    alpha: localProgress === 0 && progress < delay ? 0 : (1 - localProgress) * 0.34,
    lineWidth: 1.8 * (1 - localProgress),
  };
}

export function impactBurstMotion(progress) {
  if (!Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_impact_burst_progress");
  }
  const remaining = 1 - progress;
  return {
    outerRadius: 9 + progress * 46,
    innerRadius: 4 + progress * 25,
    outerAlpha: remaining * 0.82,
    innerAlpha: remaining * remaining * 0.9,
    coreAlpha: Math.max(0, 1 - progress * 5),
    glowRadius: 5 + progress * 20,
  };
}

export function rewardCoinPosition(effect, coinIndex, progress) {
  if (!effect || !Number.isFinite(effect.x) || !Number.isFinite(effect.y) ||
      !Number.isInteger(coinIndex) || coinIndex < 0 || coinIndex >= 8 ||
      !Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_reward_coin_particle");
  }
  const angle = (Math.PI * 2 * coinIndex) / 8 + (effect.createdAt % 53) * 0.002;
  const eased = 1 - Math.pow(1 - progress, 2);
  const distance = 8 + eased * (18 + (coinIndex % 3) * 5);
  return {
    x: effect.x + Math.cos(angle) * distance / 100,
    y: effect.y + Math.sin(angle) * distance / 100 - Math.sin(progress * Math.PI) * 0.045,
    scale: 0.65 + Math.sin(progress * Math.PI) * 0.35,
    alpha: 1 - progress,
  };
}

export function impactParticlePosition(effect, particleIndex, progress) {
  if (!effect || !Number.isFinite(effect.x) || !Number.isFinite(effect.y) ||
      !Number.isInteger(particleIndex) || particleIndex < 0 || particleIndex >= 12 ||
      !Number.isFinite(progress) || progress < 0 || progress > 1) {
    throw new TypeError("invalid_impact_particle");
  }
  const angle = (Math.PI * 2 * particleIndex) / 12 + (effect.createdAt % 97) * 0.001;
  // Sparks accelerate outward, then ease into a soft downward drift like
  // glowing fragments settling through water.
  const easedTravel = 1 - Math.pow(1 - progress, 2);
  const distance = 10 + easedTravel * (24 + (particleIndex % 4) * 5);
  return {
    x: effect.x + Math.cos(angle) * distance,
    y: effect.y + Math.sin(angle) * distance + progress * progress * 8,
  };
}

export function isSafeStagingEndpoints(shotEndpoint, worldSocket) {
  try {
    const shot = new URL(shotEndpoint);
    const world = new URL(worldSocket);
    const productionHost = "ethiopia-fish-game.onrender.com";
    const isProductionHost = (hostname) => {
      const normalized = (hostname.endsWith(".") ? hostname.slice(0, -1) : hostname).toLowerCase();
      return normalized === productionHost || normalized.endsWith(`.${productionHost}`);
    };
    return shot.protocol === "https:" &&
      world.protocol === "wss:" &&
      !isProductionHost(shot.hostname) &&
      !isProductionHost(world.hostname) &&
      !shot.username && !shot.password && !world.username && !world.password &&
      shot.pathname === "/api/shoot" && world.pathname === "/ws/world" &&
      !shot.search && !shot.hash && !world.search && !world.hash;
  } catch {
    return false;
  }
}

export function startStagingFishArcade({
  root = document,
  telegram = globalThis.Telegram?.WebApp,
  requestFrame = globalThis.requestAnimationFrame,
  cancelFrame = globalThis.cancelAnimationFrame,
} = {}) {
  const canvas = root.querySelector("#ocean");
  const status = root.querySelector("#connection-status");
  const balance = root.querySelector("#coin-balance");
  const amountInput = root.querySelector("#shot-amount");
  const amountLabel = root.querySelector("#shot-amount-label");
  const message = root.querySelector("#game-message");
  const config = root.querySelector("#staging-config")?.dataset;
  if (!canvas || !status || !balance || !amountInput || !amountLabel || !message || !config) {
    throw new Error("staging_game_markup_missing");
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("canvas_unavailable");

  const shotEndpoint = config.shotEndpoint || "";
  const worldSocket = config.worldSocket || "";
  if (shotEndpoint.includes("STAGING_") || worldSocket.includes("STAGING_") ||
      !isSafeStagingEndpoints(shotEndpoint, worldSocket)) {
    status.textContent = "Staging services not configured";
    status.dataset.state = "unconfigured";
    return { close() {} };
  }
  if (!telegram || typeof telegram.initData !== "string") {
    status.textContent = "Open this game inside Telegram";
    status.dataset.state = "auth-required";
    return { close() {} };
  }

  telegram.ready?.();
  telegram.expand?.();
  const fish = new Map();
  const fishSpawnedAt = new Map();
  const fishRenderedAngles = new Map();
  let width = 0;
  let height = 0;
  let frame = 0;
  let frameHandle = null;
  let lastWorldMoveAt = Date.now();
  let closed = false;
  let lastShotAt = 0;
  let lastImpactAt = 0;
  let aim = { x: 0.5, y: 0.5 };
  let lockedFishId = null;
  let cannonAngle = -Math.PI / 2;
  let lastCannonAngleAt = Date.now();
  const projectiles = [];
  const feedbackEffects = [];
  let coinCountStart = 0;
  let coinCountTarget = 0;
  let coinCountStartedAt = 0;
  const setAuthoritativeBalance = (coins) => {
    if (!Number.isSafeInteger(coins) || coins < 0) return;
    const current = Number(balance.textContent);
    coinCountStart = Number.isSafeInteger(current) && current >= 0 ? current : coins;
    coinCountTarget = coins;
    coinCountStartedAt = Date.now();
    if (coinCountStart === coinCountTarget) balance.textContent = String(coins);
  };
  const soundButton = root.querySelector("#sound-toggle");
  const soundController = createArcadeSoundController({ playTone: createBrowserArcadeTone() });
  const updateSoundButton = () => {
    if (!soundButton) return;
    const enabled = soundController.isEnabled();
    soundButton.textContent = enabled ? "Sound on" : "Sound off";
    soundButton.setAttribute("aria-pressed", String(enabled));
  };
  const toggleSound = () => {
    soundController.setEnabled(!soundController.isEnabled());
    updateSoundButton();
  };
  soundButton?.addEventListener("click", toggleSound);
  updateSoundButton();

  const resize = () => {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(globalThis.devicePixelRatio || 1, 2);
    width = Math.max(1, rect.width);
    height = Math.max(1, rect.height);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  resize();
  globalThis.addEventListener?.("resize", resize);

  const render = () => {
    if (!shouldRenderFrame(root.hidden, closed)) {
      frameHandle = null;
      return;
    }
    ctx.clearRect(0, 0, width, height);
    const renderNow = Date.now();
    if (coinCountStartedAt > 0) {
      const countProgress = Math.min(1, (renderNow - coinCountStartedAt) / 480);
      balance.textContent = String(coinCounterValue(coinCountStart, coinCountTarget, countProgress));
      if (countProgress >= 1) coinCountStartedAt = 0;
    }
    const shake = impactShakeOffset(renderNow, lastImpactAt);
    ctx.save();
    ctx.translate(shake.x, shake.y);
    const sky = ctx.createLinearGradient(0, 0, 0, height);
    sky.addColorStop(0, "#087ca7");
    sky.addColorStop(0.55, "#04517a");
    sky.addColorStop(1, "#031d3a");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, width, height);
    // Broad, low-opacity light blooms soften the water column and make
    // the sun shafts feel embedded in the scene rather than flat overlays.
    for (let i = 0; i < 4; i += 1) {
      const bloom = waterLightBloomMotion(i, frame, width, height);
      const glow = ctx.createRadialGradient(
        bloom.x, bloom.y, 0, bloom.x, bloom.y, bloom.radius,
      );
      glow.addColorStop(0, `rgba(164, 241, 255, ${bloom.alpha})`);
      glow.addColorStop(1, "rgba(164, 241, 255, 0)");
      ctx.fillStyle = glow;
      ctx.fillRect(
        bloom.x - bloom.radius, bloom.y - bloom.radius,
        bloom.radius * 2, bloom.radius * 2,
      );
    }
    // Soft moving light shafts and layered seabed contours give the arena
    // depth without affecting authoritative entity positions.
    ctx.save();
    for (let i = 0; i < 5; i += 1) {
      const motion = underwaterLightRayMotion(i, frame, width, height);
      const rayX = ((i * width * 0.27 + frame * 0.18 + motion.drift) % (width + 120)) - 60;
      ctx.globalAlpha = motion.alpha;
      const ray = ctx.createLinearGradient(rayX, 0, rayX + motion.width, height * 0.72);
      ray.addColorStop(0, "rgba(190,250,255,.42)");
      ray.addColorStop(1, "rgba(190,250,255,0)");
      ctx.fillStyle = ray;
      ctx.beginPath();
      ctx.moveTo(rayX - 22, 0);
      ctx.lineTo(rayX + 22, 0);
      ctx.lineTo(rayX + 150, height * 0.72);
      ctx.lineTo(rayX + 65, height * 0.72);
      ctx.closePath();
      ctx.fill();
    }
    ctx.restore();
    // Moving caustic highlights mimic sunlight rippling through clear water.
    for (let i = 0; i < 10; i++) {
      const patch = waterCausticPatch(i, frame, width, height);
      ctx.save();
      ctx.globalAlpha = patch.alpha;
      ctx.strokeStyle = "#b8f5ff";
      ctx.lineWidth = 1.3;
      ctx.beginPath();
      ctx.ellipse(patch.x, patch.y, patch.radiusX, patch.radiusY,
        patch.rotation, 0.12, Math.PI * 1.82);
      ctx.stroke();
      ctx.restore();
    }
    // Tiny drifting plankton specks add depth between fish and reef layers.
    for (let i = 0; i < 32; i++) {
      const speck = ambientPlanktonPosition(i, frame, width, height);
      ctx.save();
      ctx.globalAlpha = speck.alpha;
      ctx.fillStyle = "#c8f7ff";
      ctx.shadowColor = "#8cecff";
      ctx.shadowBlur = 5;
      ctx.beginPath();
      ctx.arc(speck.x, speck.y, speck.radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    for (let i = 0; i < 18; i++) {
      const bubble = ambientBubblePosition(i, frame, width, height);
      ctx.beginPath();
      ctx.arc(bubble.x, bubble.y, bubble.radius, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(190,245,255,.12)";
      ctx.fill();
      ctx.strokeStyle = "rgba(220,250,255,.34)";
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(bubble.x - bubble.radius * 0.28, bubble.y - bubble.radius * 0.3, Math.max(0.6, bubble.radius * 0.2), 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,.48)";
      ctx.fill();
    }
    ctx.save();
    ctx.fillStyle = "rgba(1,20,37,.28)";
    ctx.beginPath();
    ctx.moveTo(0, height);
    ctx.quadraticCurveTo(width * 0.22, height - 34, width * 0.48, height - 12);
    ctx.quadraticCurveTo(width * 0.76, height - 42, width, height - 18);
    ctx.lineTo(width, height);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = "rgba(83,205,211,.22)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, height - 16);
    ctx.quadraticCurveTo(width * 0.22, height - 50, width * 0.48, height - 28);
    ctx.quadraticCurveTo(width * 0.76, height - 58, width, height - 34);
    ctx.stroke();
    ctx.restore();
    // Tiny sand glints shimmer along the seabed as a decorative depth layer.
    for (let i = 0; i < 16; i++) {
      const sparkle = seabedSparkleMotion(i, frame, width, height);
      ctx.save();
      ctx.globalAlpha = sparkle.alpha;
      ctx.fillStyle = "#b9f7ee";
      ctx.shadowColor = "#8cebdc";
      ctx.shadowBlur = 5;
      ctx.beginPath();
      ctx.arc(sparkle.x, sparkle.y, sparkle.radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    // Rounded reef stones and sand ripples add a layered arcade seabed.
    // These are visual-only decorations and never affect collision or rewards.
    for (let side = 0; side < 2; side += 1) {
      const reefX = side === 0 ? width * 0.055 : width * 0.945;
      for (let rock = 0; rock < 4; rock += 1) {
        const rockX = reefX + (rock - 1.5) * width * 0.018;
        const rockY = height - 9 - (rock % 2) * 8;
        const rockW = width * (0.018 + (rock % 3) * 0.006);
        const rockH = height * (0.018 + (rock % 2) * 0.012);
        const stone = ctx.createLinearGradient(rockX, rockY - rockH, rockX, rockY + rockH);
        stone.addColorStop(0, ["#8caeb0", "#8c9d9d", "#789da0", "#a6aaa0"][rock]);
        stone.addColorStop(1, "#294c59");
        ctx.save();
        ctx.fillStyle = stone;
        ctx.strokeStyle = "rgba(190,232,222,.24)";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.ellipse(rockX, rockY, rockW, rockH, (rock - 1.5) * 0.12, Math.PI, Math.PI * 2);
        ctx.lineTo(rockX + rockW, height + 2);
        ctx.lineTo(rockX - rockW, height + 2);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        ctx.globalAlpha = 0.32;
        ctx.fillStyle = "#d8eee0";
        ctx.beginPath();
        ctx.ellipse(rockX - rockW * 0.22, rockY - rockH * 0.42, rockW * 0.22, rockH * 0.13, -0.25, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }
    for (let ripple = 0; ripple < 9; ripple += 1) {
      const x = ((ripple * 0.137 + 0.04) % 1) * width;
      const y = height - 7 - (ripple % 3) * 5;
      ctx.save();
      ctx.globalAlpha = 0.16 + (ripple % 3) * 0.035;
      ctx.strokeStyle = ripple % 2 ? "#f5d59a" : "#9bd8c8";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.ellipse(x, y, 8 + (ripple % 4) * 4, 1.8, 0, 0.15, Math.PI * 0.9);
      ctx.stroke();
      ctx.restore();
    }
    // Decorative reef gardens stay anchored to the seabed while their soft
    // branches sway gently; they never participate in collision or rewards.
    for (let side = 0; side < 2; side += 1) {
      const reefX = side === 0 ? width * 0.08 : width * 0.92;
      for (let branch = 0; branch < 4; branch += 1) {
        const baseX = reefX + (branch - 1.5) * 13;
        const baseY = height - 5;
        const branchMotion = reefBranchMotion(side * 4 + branch, frame);
        const sway = branchMotion.sway;
        const stemHeight = branchMotion.height;
        ctx.save();
        ctx.lineCap = "round";
        ctx.strokeStyle = ["#e77b75", "#f1b65d", "#69c9a7", "#9a8be8"][branch];
        ctx.globalAlpha = 0.72 * branchMotion.pulse;
        ctx.lineWidth = 4 + (branch % 2);
        ctx.beginPath();
        ctx.moveTo(baseX, baseY);
        ctx.quadraticCurveTo(baseX + sway, baseY - stemHeight * 0.55,
          baseX + sway * 1.5, baseY - stemHeight);
        ctx.stroke();
        ctx.fillStyle = ["#ff9a8e", "#ffd27a", "#8ce4bd", "#b7a8ff"][branch];
        for (let bud = 1; bud <= 3; bud += 1) {
          const budY = baseY - stemHeight * bud / 4;
          const budX = baseX + sway * bud / 4;
          ctx.beginPath();
          ctx.arc(budX - 5, budY, 3.2, 0, Math.PI * 2);
          ctx.arc(budX + 5, budY - 2, 3.2, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
      for (let leaf = 0; leaf < 3; leaf += 1) {
        const x = reefX + (leaf - 1) * 10;
        const sway = Math.sin(frame * 0.035 + leaf + side) * 7;
        ctx.save();
        ctx.strokeStyle = "#45b99a";
        ctx.lineWidth = 3;
        ctx.globalAlpha = 0.55;
        ctx.beginPath();
        ctx.moveTo(x, height - 2);
        ctx.quadraticCurveTo(x + sway, height - 24, x + sway * 1.8, height - 48 - leaf * 5);
        ctx.stroke();
        ctx.restore();
      }
    }
    // Soft anemone fans sway above the reef as decorative background only.
    const anemoneColors = ["#e78bd0", "#9b9bea", "#f3a76d", "#76d6c1", "#d9a0ee", "#f2c36f"];
    for (let i = 0; i < 6; i += 1) {
      const motion = reefAnemoneMotion(i, frame);
      const side = i % 2 === 0 ? 0 : 1;
      const baseX = side === 0 ? width * (0.035 + (i % 3) * 0.035) : width * (0.965 - (i % 3) * 0.035);
      const baseY = height - 8 - (i % 3) * 5;
      ctx.save();
      ctx.globalAlpha = motion.pulse * 0.72;
      ctx.strokeStyle = anemoneColors[i];
      ctx.fillStyle = anemoneColors[i];
      ctx.lineWidth = 3;
      ctx.lineCap = "round";
      for (let tentacle = 0; tentacle < 7; tentacle += 1) {
        const spread = (tentacle - 3) * 3.2;
        const curl = Math.sin(frame * 0.04 + tentacle * 0.8 + i) * 3;
        ctx.beginPath();
        ctx.moveTo(baseX, baseY);
        ctx.quadraticCurveTo(
          baseX + spread * 0.5 + motion.sway,
          baseY - motion.height * 0.58,
          baseX + spread + motion.sway + curl,
          baseY - motion.height,
        );
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(baseX + spread + motion.sway + curl, baseY - motion.height, 2.1, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }
    const visualElapsed = Math.min(0.2, Math.max(0, (Date.now() - lastWorldMoveAt) / 1000));
    if (lockedFishId !== null && !fish.has(lockedFishId)) lockedFishId = null;
    for (const [fishId, spawnedAt] of fishSpawnedAt) {
      if (!fish.has(fishId) || renderNow - spawnedAt >= 650) fishSpawnedAt.delete(fishId);
    }
    const activeFishIds = new Set(fish.keys());
    for (const fishId of fishRenderedAngles.keys()) {
      if (!activeFishIds.has(fishId)) fishRenderedAngles.delete(fishId);
    }
    const schoolPeers = [...fish.values()];
    const renderOrder = [...schoolPeers].sort((left, right) =>
      fishDepthProfile(left.fish_id, fishDisplayPosition(left, visualElapsed).y).sortKey -
      fishDepthProfile(right.fish_id, fishDisplayPosition(right, visualElapsed).y).sortKey);
    for (const item of renderOrder) {
      const displayPosition = fishDisplayPosition(item, visualElapsed);
      const currentDrift = fishCurrentDrift(item.fish_id, frame);
      const speciesMotion = fishSpeciesSwimMotion(item.fish_id, item.kind, item.radius, frame);
      const dartMotion = appearanceIsSchoolEligible(item.kind) && item.kind === "fish"
        ? fishDartMotion(item.fish_id, item.radius, frame)
        : { x: 0, y: 0, active: false };
      const schoolMotion = appearanceIsSchoolEligible(item.kind)
        ? fishSchoolMotion(item, schoolPeers, frame)
        : { x: 0, y: 0, count: 0 };
      const x = displayPosition.x * width + fishHorizontalOffset(item.fish_id, frame) + currentDrift.x + schoolMotion.x + speciesMotion.x + dartMotion.x;
      const y = displayPosition.y * height + fishVisualOffset(item.fish_id, frame) + currentDrift.y + schoolMotion.y + speciesMotion.y + dartMotion.y;
      const appearance = entityAppearance(item.kind);
      const depthProfile = fishDepthProfile(item.fish_id, displayPosition.y);
      const fontSize = Math.max(25, Math.min(64, item.radius * Math.min(width, height) * 2.2)) * entityVisualScale(item.kind, item.fish_id) * depthProfile.scale;
      const margin = fontSize * 0.7;
      const positions = fishRenderPositions(x, y, margin, width, height);
      const baseAngle = appearance.isHazard
        ? fishFacingAngle(item.vx, item.vy)
        : fishSchoolHeading(item, schoolPeers);
      const targetAngle = appearance.isHazard
        ? baseAngle
        : baseAngle + fishSwimSway(item.fish_id, frame) + fishDartLean(dartMotion);
      const previousAngle = fishRenderedAngles.get(item.fish_id) ?? targetAngle;
      const angle = smoothFishHeading(previousAngle, targetAngle);
      fishRenderedAngles.set(item.fish_id, angle);
      for (const point of positions) {
        ctx.save();
        ctx.translate(point.x, point.y);
        ctx.rotate(angle + fishTurnBank(previousAngle, targetAngle));
        ctx.globalAlpha *= depthProfile.alpha;
        const spawnedAt = fishSpawnedAt.get(item.fish_id);
        if (spawnedAt !== undefined) {
          const entranceDuration = item.radius >= 0.075 ? 950 : 650;
          const entrance = entitySpawnMotion(
            Math.max(0, renderNow - spawnedAt), entranceDuration, item.vx, item.vy, item.radius);
          ctx.globalAlpha *= entrance.alpha;
          ctx.scale(entrance.scale, entrance.scale);
          ctx.translate(entrance.offsetX, entrance.offsetY - entrance.lift);
        }
        const shadow = fishShadowProfile(fontSize, depthProfile.depth);
        ctx.save();
        ctx.globalAlpha *= shadow.alpha;
        ctx.shadowColor = "rgba(0, 8, 24, .72)";
        ctx.shadowBlur = shadow.blur;
        ctx.shadowOffsetY = shadow.offsetY;
        ctx.fillStyle = "rgba(0, 8, 24, .72)";
        ctx.beginPath();
        ctx.ellipse(0, shadow.y, shadow.radiusX, shadow.radiusY, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        if (!appearance.isHazard) {
          const bodyFlex = fishBodyFlex(item.fish_id, frame);
          ctx.scale(bodyFlex.scaleX, bodyFlex.scaleY);
        }
        const motion = appearance.isHazard ? hazardMotion(item.kind, item.fish_id, frame) : null;
        if (motion) ctx.rotate(motion.rotation);
        if (item.kind === "shark") {
          const lunge = sharkLungeMotion(item.fish_id, frame);
          ctx.translate(fontSize * 0.14 * lunge.surge, 0);
        }
        if (item.kind === "scorpion" || item.kind === "strong_scorpion") {
          const pounce = scorpionPounceMotion(item.fish_id, frame, item.kind);
          const reach = item.kind === "strong_scorpion" ? 0.19 : 0.12;
          ctx.translate(fontSize * reach * pounce.surge, 0);
        }
        ctx.translate(0, fishBodyBob(item.fish_id, frame, fontSize));
        if (item.kind === "golden_fish") {
          ctx.shadowColor = "#ffd166";
          ctx.shadowBlur = 22;
        } else {
          ctx.shadowColor = "rgba(0,0,0,.35)";
          ctx.shadowBlur = 8;
        }
        if (item.kind === "golden_fish") {
          const aura = goldenFishAura(frame, fontSize);
          ctx.save();
          ctx.globalAlpha = aura.alpha;
          ctx.strokeStyle = "#ffe58a";
          ctx.lineWidth = Math.max(1.5, fontSize * 0.045);
          ctx.beginPath();
          ctx.arc(0, 0, aura.radius, 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        }
        if (appearance.isHazard) {
          const hazardColors = { shark: "#70eaff", scorpion: "#d9a0ff", strong_scorpion: "#ff6b6b", bomb: "#ff9b55" };
          const hazardColor = hazardColors[item.kind];
          const strongPulse = item.kind === "strong_scorpion"
            ? 0.5 + (Math.sin(frame * 0.12 + item.fish_id.length) + 1) * 0.25
            : 0;
          if (item.kind === "strong_scorpion") {
            // A pulsing red aura makes the high-value hazard instantly recognizable.
            ctx.shadowColor = hazardColor;
            ctx.shadowBlur = 10 + strongPulse * 18;
          }
          ctx.strokeStyle = hazardColor;
          ctx.lineWidth = item.kind === "strong_scorpion" ? 3 + strongPulse * 2 : 2.5;
          ctx.setLineDash(item.kind === "scorpion" || item.kind === "strong_scorpion" ? [5, 4] : []);
          ctx.beginPath();
          ctx.arc(0, 0, fontSize * (item.kind === "bomb" ? 0.68 : 0.58), 0, Math.PI * 2);
          ctx.stroke();
          if (item.kind === "strong_scorpion") {
            ctx.setLineDash([]);
            ctx.globalAlpha = 0.45 + strongPulse * 0.35;
            ctx.lineWidth = 1.5;
            ctx.beginPath();
            ctx.arc(0, 0, fontSize * (0.78 + strongPulse * 0.12), 0, Math.PI * 2);
            ctx.stroke();
            ctx.globalAlpha = 1;
            ctx.shadowBlur = 0;
          }
          ctx.setLineDash([]);
          if (item.kind === "shark") {
            ctx.globalAlpha = 0.72;
            ctx.beginPath();
            ctx.arc(0, 0, fontSize * 0.78, Math.PI * 0.12, Math.PI * 0.88);
            ctx.stroke();
            ctx.globalAlpha = 1;
          } else if (item.kind === "bomb") {
            // The bomb halo brightens and expands rhythmically like a warning fuse.
            ctx.globalAlpha = 0.42 + motion.pulse * 0.5;
            ctx.lineWidth = 2 + motion.pulse * 1.5;
            ctx.beginPath();
            ctx.arc(0, 0, fontSize * (0.76 + motion.pulse * 0.08), 0, Math.PI * 2);
            ctx.stroke();
            ctx.globalAlpha = 1;
          }
          if (item.kind === "shark") {
            // Streamlined shark silhouette with a moving tail and dorsal fin.
            const finSway = sharkFinSway(item.fish_id, frame);
            const threatPulse = sharkThreatPulse(item.fish_id, frame);
            // A pulsing warning ring signals a dangerous shark; it is visual only.
            ctx.save();
            ctx.globalAlpha = 0.16 + threatPulse * 0.22;
            ctx.strokeStyle = "#ff755e";
            ctx.lineWidth = 1.5 + threatPulse * 1.8;
            ctx.beginPath();
            ctx.arc(0, 0, fontSize * (0.82 + threatPulse * 0.12), 0, Math.PI * 2);
            ctx.stroke();
            ctx.restore();
            const length = fontSize * 0.9;
            const height = fontSize * 0.34;
            const sharkGradient = ctx.createLinearGradient(0, -height, 0, height);
            sharkGradient.addColorStop(0, "#b9e8ee");
            sharkGradient.addColorStop(0.48, "#6daab8");
            sharkGradient.addColorStop(1, "#315c75");
            ctx.fillStyle = sharkGradient;
            ctx.strokeStyle = "#c5f5fa";
            ctx.lineWidth = Math.max(1.5, fontSize * 0.035);
            ctx.beginPath();
            ctx.moveTo(-length * 0.42, 0);
            ctx.quadraticCurveTo(-length * 0.08, -height * 1.02, length * 0.43, -height * 0.1);
            ctx.quadraticCurveTo(length * 0.52, 0, length * 0.43, height * 0.1);
            ctx.quadraticCurveTo(-length * 0.08, height * 0.72, -length * 0.42, 0);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
            ctx.fillStyle = "#5d93a5";
            ctx.beginPath();
            ctx.moveTo(-length * 0.22, -height * 0.5);
            ctx.lineTo(-length * 0.02, -height * (1.75 + finSway * 2));
            ctx.lineTo(length * 0.14, -height * 0.48);
            ctx.closePath();
            ctx.fill();
            ctx.beginPath();
            ctx.moveTo(-length * 0.34, 0);
            ctx.lineTo(-length * (0.72 + finSway), -height * 0.76);
            ctx.lineTo(-length * 0.62, 0);
            ctx.lineTo(-length * (0.72 - finSway), height * 0.76);
            ctx.closePath();
            ctx.fill();
            ctx.beginPath();
            ctx.moveTo(-length * 0.02, height * 0.35);
            ctx.lineTo(length * 0.13, height * 1.02);
            ctx.lineTo(length * 0.28, height * 0.2);
            ctx.closePath();
            ctx.fill();
            ctx.strokeStyle = "rgba(20,54,75,.8)";
            ctx.lineWidth = Math.max(1, fontSize * 0.025);
            for (let gill = 0; gill < 3; gill += 1) {
              ctx.beginPath();
              ctx.moveTo(length * (0.08 - gill * 0.065), -height * 0.2);
              ctx.lineTo(length * (0.08 - gill * 0.065), height * 0.28);
              ctx.stroke();
            }
            ctx.fillStyle = "#fff";
            ctx.beginPath();
            ctx.arc(length * 0.31, -height * 0.18, Math.max(2, fontSize * 0.055), 0, Math.PI * 2);
            ctx.fill();
            ctx.fillStyle = "#09283c";
            ctx.beginPath();
            ctx.arc(length * 0.33, -height * 0.18, Math.max(1, fontSize * 0.027), 0, Math.PI * 2);
            ctx.fill();
            const jawOpen = sharkJawOpen(item.fish_id, frame);
            ctx.fillStyle = "#173f58";
            ctx.beginPath();
            ctx.moveTo(length * 0.43, height * 0.08);
            ctx.quadraticCurveTo(length * 0.27, height * (0.3 + jawOpen * 0.5),
              length * 0.13, height * (0.24 + jawOpen * 0.64));
            ctx.quadraticCurveTo(length * 0.27, height * (0.16 + jawOpen * 0.24),
              length * 0.43, height * 0.08);
            ctx.closePath();
            ctx.fill();
            ctx.strokeStyle = "#f4fbff";
            ctx.lineWidth = Math.max(1, fontSize * 0.018);
            ctx.beginPath();
            ctx.moveTo(length * 0.37, height * 0.14);
            ctx.lineTo(length * 0.25, height * (0.2 + jawOpen * 0.2));
            ctx.lineTo(length * 0.36, height * 0.25);
            ctx.stroke();
            // Tiny teeth accent the jaw without changing the server hit area.
            ctx.fillStyle = "#f5fbff";
            for (let tooth = 0; tooth < 3; tooth += 1) {
              const toothX = length * (0.29 + tooth * 0.035);
              ctx.beginPath();
              ctx.moveTo(toothX, height * (0.17 + jawOpen * 0.12));
              ctx.lineTo(toothX + length * 0.018, height * (0.24 + jawOpen * 0.2));
              ctx.lineTo(toothX + length * 0.034, height * (0.17 + jawOpen * 0.12));
              ctx.closePath();
              ctx.fill();
            }
          } else {
            if (item.kind === "bomb" || item.kind === "scorpion" || item.kind === "strong_scorpion") {
              drawArcadeHazard(ctx, item.kind, fontSize, frame);
            }
            if (item.kind === "scorpion" || item.kind === "strong_scorpion") {
              const snap = scorpionClawSnap(item.fish_id, frame);
              const clawScale = item.kind === "strong_scorpion" ? 1.22 : 1;
              const spread = fontSize * (0.27 + snap * 0.13) * clawScale;
              ctx.save();
              ctx.strokeStyle = item.kind === "strong_scorpion" ? "#ffb1a5" : "#e7c4ff";
              ctx.lineWidth = Math.max(2, fontSize * 0.065);
              ctx.lineCap = "round";
              for (const side of [-1, 1]) {
                ctx.beginPath();
                ctx.moveTo(side * fontSize * 0.18, -fontSize * 0.12);
                ctx.quadraticCurveTo(side * (fontSize * 0.34 + snap * fontSize * 0.06),
                  -fontSize * 0.38, side * spread, -fontSize * 0.31);
                ctx.moveTo(side * spread, -fontSize * 0.31);
                ctx.lineTo(side * (spread - fontSize * 0.12), -fontSize * (0.19 + snap * 0.08));
                ctx.moveTo(side * spread, -fontSize * 0.31);
                ctx.lineTo(side * (spread - fontSize * 0.12), -fontSize * (0.43 - snap * 0.08));
                ctx.stroke();
              }
              // Animated tail and raised stinger complete the scorpion silhouette.
              const sting = scorpionStingerSwing(item.fish_id, frame, item.kind);
              ctx.beginPath();
              ctx.strokeStyle = item.kind === "strong_scorpion" ? "#ff8e83" : "#c99be8";
              ctx.lineWidth = Math.max(2.2, fontSize * 0.075);
              ctx.lineCap = "round";
              ctx.moveTo(0, -fontSize * 0.24);
              ctx.bezierCurveTo(fontSize * (0.12 + sting), -fontSize * 0.52,
                fontSize * (0.24 + sting), -fontSize * 0.72,
                fontSize * (0.08 + sting * 0.7), -fontSize * 0.82);
              ctx.stroke();
              ctx.fillStyle = "#ffb36b";
              ctx.beginPath();
              ctx.moveTo(fontSize * (0.08 + sting * 0.7), -fontSize * 0.82);
              ctx.lineTo(fontSize * (0.02 + sting * 0.7), -fontSize * 0.69);
              ctx.lineTo(fontSize * (0.16 + sting * 0.7), -fontSize * 0.73);
              ctx.closePath();
              ctx.fill();
              ctx.restore();
            }
          }
        } else {
          // Draw fish as animated arcade sprites instead of static emoji.
          const bodyProfile = fishBodyProfile(item.fish_id, item.kind);
          const bodyLength = fontSize * 0.92 * bodyProfile.length;
          const bodyHeight = fontSize * 0.52 * bodyProfile.height;
          const tailSwing = fishTailSwing(item.fish_id, frame, fontSize, item.radius);
          const wake = fishWakeMotion(item.fish_id, frame, Math.hypot(item.vx, item.vy));
          ctx.save();
          ctx.globalAlpha *= wake.alpha;
          ctx.strokeStyle = item.kind === "golden_fish" ? "#ffe8a6" : "#b8eaff";
          ctx.lineWidth = Math.max(1, fontSize * 0.025);
          ctx.lineCap = "round";
          for (const side of [-1, 1]) {
            ctx.beginPath();
            ctx.moveTo(-bodyLength * 0.48, side * bodyHeight * 0.16 + tailSwing * 0.12);
            ctx.quadraticCurveTo(
              -bodyLength * 0.48 - wake.length * 0.5,
              side * (bodyHeight * 0.16 + wake.spread),
              -bodyLength * 0.48 - wake.length,
              side * (bodyHeight * 0.16 + wake.spread * 1.4),
            );
            ctx.stroke();
          }
          ctx.restore();
          const bodyGradient = ctx.createLinearGradient(-bodyLength * 0.45, -bodyHeight, bodyLength * 0.4, bodyHeight);
          const palette = fishColorPalette(item.fish_id, item.kind);
          bodyGradient.addColorStop(0, palette.light);
          bodyGradient.addColorStop(0.45, palette.mid);
          bodyGradient.addColorStop(1, palette.dark);
          ctx.fillStyle = bodyGradient;
          ctx.strokeStyle = palette.outline;
          ctx.lineWidth = Math.max(1.5, fontSize * 0.045);
          ctx.beginPath();
          ctx.moveTo(-bodyLength * 0.38, 0);
          ctx.lineTo(-bodyLength * (0.34 - bodyProfile.tail * 1.06), -bodyHeight * 0.72 + tailSwing);
          ctx.lineTo(-bodyLength * (0.34 - bodyProfile.tail * bodyProfile.tailFork), tailSwing);
          ctx.lineTo(-bodyLength * (0.34 - bodyProfile.tail * 1.06), bodyHeight * 0.72 + tailSwing);
          ctx.lineTo(-bodyLength * 0.38, 0);
          ctx.fill();
          ctx.stroke();
          ctx.beginPath();
          if (bodyProfile.bodyShape === "slender") {
            ctx.moveTo(-bodyLength * 0.48, 0);
            ctx.quadraticCurveTo(-bodyLength * 0.12, -bodyHeight * 0.72, bodyLength * 0.48, 0);
            ctx.quadraticCurveTo(-bodyLength * 0.12, bodyHeight * 0.72, -bodyLength * 0.48, 0);
          } else if (bodyProfile.bodyShape === "deep") {
            ctx.moveTo(-bodyLength * 0.42, 0);
            ctx.quadraticCurveTo(-bodyLength * 0.22, -bodyHeight * 1.34, bodyLength * 0.28, -bodyHeight * 0.78);
            ctx.quadraticCurveTo(bodyLength * 0.62, 0, bodyLength * 0.28, bodyHeight * 0.78);
            ctx.quadraticCurveTo(-bodyLength * 0.22, bodyHeight * 1.34, -bodyLength * 0.42, 0);
          } else if (bodyProfile.bodyShape === "diamond") {
            ctx.moveTo(-bodyLength * 0.48, 0);
            ctx.quadraticCurveTo(-bodyLength * 0.08, -bodyHeight * 1.18, bodyLength * 0.48, 0);
            ctx.quadraticCurveTo(-bodyLength * 0.08, bodyHeight * 1.18, -bodyLength * 0.48, 0);
          } else {
            ctx.ellipse(0, 0, bodyLength * (bodyProfile.bodyShape === "round" ? 0.43 : 0.48),
              bodyHeight * (bodyProfile.bodyShape === "round" ? 1.12 : 1), 0, 0, Math.PI * 2);
          }
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
          // Each fish gets a deterministic natural marking pattern.
          const markings = fishMarkingStyle(item.fish_id);
          if (markings.pattern !== "plain") {
            ctx.save();
            ctx.beginPath();
            ctx.ellipse(0, 0, bodyLength * 0.46, bodyHeight * 0.94, 0, 0, Math.PI * 2);
            ctx.clip();
            ctx.strokeStyle = palette.detail;
            ctx.fillStyle = palette.detail;
            ctx.lineWidth = Math.max(1, fontSize * 0.025);
            for (let mark = 0; mark < markings.count; mark += 1) {
              const x = (mark - (markings.count - 1) / 2) * bodyLength * 0.2;
              if (markings.pattern === "spots" || markings.pattern === "speckles") {
                const radius = bodyHeight * (markings.pattern === "spots" ? 0.13 : 0.07);
                ctx.beginPath();
                ctx.arc(x + (markings.offset - 0.5) * bodyLength * 0.06,
                  -bodyHeight * 0.08, radius, 0, Math.PI * 2);
                ctx.fill();
              } else {
                ctx.beginPath();
                ctx.moveTo(x - bodyLength * 0.035, -bodyHeight * 0.78);
                ctx.quadraticCurveTo(x + bodyLength * 0.08, 0,
                  x - bodyLength * 0.035, bodyHeight * 0.78);
                ctx.stroke();
              }
            }
            ctx.restore();
          }
          // Dorsal and lower fins flex gently with the swimming stroke.
          const finFlutter = fishFinFlutter(item.fish_id, frame, fontSize, item.radius);
          ctx.fillStyle = palette.fin;
          ctx.beginPath();
          if (bodyProfile.dorsalStyle === "sail") {
            ctx.moveTo(-bodyLength * 0.12, -bodyHeight * 0.78);
            ctx.bezierCurveTo(-bodyLength * 0.02, -bodyHeight * 1.18 - finFlutter * 0.12,
              bodyLength * 0.12, -bodyHeight * (1.52 + bodyProfile.dorsal * 0.12),
              bodyLength * 0.34, -bodyHeight * 0.58);
          } else if (bodyProfile.dorsalStyle === "spiny") {
            ctx.moveTo(-bodyLength * 0.12, -bodyHeight * 0.78);
            for (let spine = 0; spine < 5; spine += 1) {
              const x = -bodyLength * 0.08 + spine * bodyLength * 0.075;
              ctx.lineTo(x, -bodyHeight * (1.04 + (spine % 2) * 0.16) - finFlutter * 0.08);
            }
            ctx.lineTo(bodyLength * 0.3, -bodyHeight * 0.62);
          } else if (bodyProfile.dorsalStyle === "twin") {
            ctx.moveTo(-bodyLength * 0.12, -bodyHeight * 0.8);
            ctx.quadraticCurveTo(bodyLength * 0.0, -bodyHeight * 1.14 - finFlutter * 0.1,
              bodyLength * 0.12, -bodyHeight * 0.78);
            ctx.lineTo(bodyLength * 0.17, -bodyHeight * 0.82);
            ctx.quadraticCurveTo(bodyLength * 0.24, -bodyHeight * 1.02,
              bodyLength * 0.3, -bodyHeight * 0.62);
          } else {
            ctx.moveTo(-bodyLength * 0.12, -bodyHeight * 0.82);
            ctx.quadraticCurveTo(
              bodyLength * 0.02, -bodyHeight * (1.02 + bodyProfile.dorsal * 0.36) - finFlutter * 0.12,
              bodyLength * 0.3, -bodyHeight * 0.62,
            );
          }
          ctx.closePath();
          ctx.fill();
          ctx.beginPath();
          ctx.moveTo(-bodyLength * 0.05, bodyHeight * 0.78);
          ctx.quadraticCurveTo(
            bodyLength * 0.04, bodyHeight * 1.18 + finFlutter * 0.16,
            bodyLength * 0.3, bodyHeight * 0.62,
          );
          ctx.closePath();
          ctx.fill();
          // A pectoral fin flutters independently from the tail.
          ctx.fillStyle = palette.fin;
          ctx.beginPath();
          ctx.moveTo(bodyLength * 0.02, bodyHeight * 0.12);
          ctx.quadraticCurveTo(bodyLength * (0.16 + bodyProfile.pectoral * 0.09), bodyHeight * (0.42 + bodyProfile.pectoral * 0.2 + finFlutter / fontSize), bodyLength * 0.36, bodyHeight * 0.18);
          ctx.closePath();
          ctx.fill();
          // Gill, eye and a small highlight make the sprite readable at phone size.
          ctx.strokeStyle = palette.detail;
          ctx.lineWidth = Math.max(1, fontSize * 0.035);
          ctx.beginPath();
          const gillPulse = fishGillPulse(item.fish_id, frame);
          ctx.arc(bodyLength * 0.12, 0, bodyHeight * 0.48 * gillPulse, -1.1, 1.1);
          ctx.stroke();
          const mouthOpen = fishMouthOpenness(item.fish_id, frame);
          ctx.fillStyle = palette.mouth;
          ctx.beginPath();
          ctx.ellipse(bodyLength * 0.445, bodyHeight * 0.16, bodyLength * 0.045,
            bodyHeight * (0.035 + mouthOpen * 0.12), 0, 0, Math.PI * 2);
          ctx.fill();
          // Small bubbles escape near the mouth on a staggered breathing cycle.
          const breathBubble = fishBreathBubble(item.fish_id, frame, fontSize);
          if (breathBubble.visible) {
            ctx.save();
            ctx.globalAlpha = breathBubble.alpha;
            ctx.strokeStyle = "#c9f5ff";
            ctx.lineWidth = Math.max(0.8, fontSize * 0.012);
            ctx.beginPath();
            ctx.arc(breathBubble.x, breathBubble.y, breathBubble.radius, 0, Math.PI * 2);
            ctx.stroke();
            ctx.restore();
          }
          const shimmer = fishScaleShimmer(item.fish_id, frame);
          ctx.globalAlpha = shimmer;
          ctx.fillStyle = "#ffffff";
          for (let scale = 0; scale < 3; scale += 1) {
            const scaleX = -bodyLength * 0.12 + scale * bodyLength * 0.17;
            const scaleY = -bodyHeight * (0.42 + (scale % 2) * 0.12);
            ctx.beginPath();
            ctx.ellipse(scaleX, scaleY, Math.max(1, fontSize * 0.035),
              Math.max(1, fontSize * 0.022), -0.25, 0, Math.PI * 2);
            ctx.fill();
          }
          ctx.globalAlpha = 1;
          const eyeOpen = fishEyeOpenness(item.fish_id, frame);
          const eyeRadius = Math.max(2, fontSize * 0.065);
          ctx.fillStyle = "#fff";
          ctx.beginPath();
          ctx.ellipse(bodyLength * 0.29, -bodyHeight * 0.24, eyeRadius, eyeRadius * eyeOpen, 0, 0, Math.PI * 2);
          ctx.fill();
          if (eyeOpen > 0.3) {
            ctx.fillStyle = "#09283c";
            ctx.beginPath();
            ctx.arc(bodyLength * 0.32, -bodyHeight * 0.24, Math.max(1, fontSize * 0.032) * eyeOpen, 0, Math.PI * 2);
            ctx.fill();
          }
          ctx.strokeStyle = "rgba(255,255,255,.45)";
          ctx.lineWidth = Math.max(1, fontSize * 0.025);
          ctx.beginPath();
          ctx.moveTo(-bodyLength * 0.22, -bodyHeight * 0.42);
          ctx.quadraticCurveTo(0, -bodyHeight * 0.68, bodyLength * 0.2, -bodyHeight * 0.38);
          ctx.stroke();
        }
        ctx.restore();
        if (!appearance.isHazard) {
          const labelWidth = item.kind === "golden_fish" ? 66 : 48;
          ctx.fillStyle = item.kind === "golden_fish" ? "rgba(103,66,5,.88)" : "rgba(2,27,48,.72)";
          ctx.beginPath();
          ctx.roundRect(point.x - labelWidth / 2, point.y + fontSize * 0.48, labelWidth, 20, 9);
          ctx.fill();
          ctx.font = "bold 12px system-ui";
          ctx.textAlign = "center";
          ctx.fillStyle = item.kind === "golden_fish" ? "#ffe08a" : "#fff4c7";
          ctx.fillText(item.kind === "golden_fish" ? `★ +${item.reward}` : `+${item.reward}`, point.x, point.y + fontSize * 0.48 + 14);
        }
      }
    }
    const cannon = { x: width / 2, y: height - 28 };
    const cannonLockTarget = lockedAimPoint(fish, lockedFishId, visualElapsed);
    const target = cannonLockTarget
      ? { x: cannonLockTarget.x * width, y: cannonLockTarget.y * height }
      : { x: aim.x * width, y: aim.y * height };
    const targetAngle = Math.atan2(target.y - cannon.y, target.x - cannon.x);
    const angleDelta = Math.min(1000, Math.max(0, renderNow - lastCannonAngleAt));
    cannonAngle = smoothCannonAngle(cannonAngle, targetAngle, angleDelta);
    lastCannonAngleAt = renderNow;
    ctx.save();
    ctx.translate(cannon.x, cannon.y);
    // Heavy circular turret base.
    ctx.shadowColor = "rgba(0,0,0,.55)";
    ctx.shadowBlur = 14;
    ctx.fillStyle = "#07304d";
    ctx.strokeStyle = "#61dce7";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(0, 0, 21, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.shadowBlur = 0;
    ctx.strokeStyle = "rgba(255,209,102,.7)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(0, 0, 14, 0, Math.PI * 2);
    ctx.stroke();
    ctx.rotate(cannonAngle);
    // A short spring-like backward kick makes each shot feel physical.
    ctx.translate(-cannonRecoil(Date.now(), lastShotAt), 0);
    ctx.lineCap = "round";
    ctx.strokeStyle = "#6b4512";
    ctx.lineWidth = 19;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(31, 0);
    ctx.stroke();
    ctx.strokeStyle = "#ffd166";
    ctx.lineWidth = 13;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(31, 0);
    ctx.stroke();
    ctx.strokeStyle = "#fff0b8";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(25, 0);
    ctx.lineTo(34, 0);
    ctx.stroke();
    ctx.fillStyle = "#f4fbff";
    ctx.beginPath();
    ctx.arc(0, 0, 12, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    const muzzle = {
      x: cannon.x + Math.cos(cannonAngle) * 36,
      y: cannon.y + Math.sin(cannonAngle) * 36,
    };
    const flash = cannonMuzzleFlash(Date.now(), lastShotAt);
    if (flash.alpha > 0) {
      ctx.save();
      ctx.translate(muzzle.x, muzzle.y);
      ctx.globalAlpha = flash.alpha;
      ctx.shadowColor = "#fff0a8";
      ctx.shadowBlur = 22;
      ctx.fillStyle = "#fff4c7";
      ctx.beginPath();
      ctx.arc(0, 0, flash.radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = flash.rayAlpha;
      ctx.strokeStyle = "#fff7cf";
      ctx.lineWidth = 2.2;
      ctx.lineCap = "round";
      for (let ray = 0; ray < 8; ray += 1) {
        const angle = (Math.PI * 2 * ray) / 8;
        const inner = flash.rayInner;
        const outer = flash.rayOuter * (ray % 2 === 0 ? 1 : 0.78);
        ctx.beginPath();
        ctx.moveTo(Math.cos(angle) * inner, Math.sin(angle) * inner);
        ctx.lineTo(Math.cos(angle) * outer, Math.sin(angle) * outer);
        ctx.stroke();
      }
      ctx.globalAlpha = flash.alpha;
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(0, 0, flash.coreRadius, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#ffd166";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(-flash.radius * 1.8, 0);
      ctx.lineTo(flash.radius * 1.8, 0);
      ctx.moveTo(0, -flash.radius * 1.8);
      ctx.lineTo(0, flash.radius * 1.8);
      ctx.stroke();
      ctx.restore();
    }

    // The reticle previews the same normalized hit radius used by the server.
    // This is visual guidance only; the server remains authoritative for hits.
    const aimTarget = findAimTarget(fish, aim, visualElapsed);
    const lockedTarget = lockedAimPoint(fish, lockedFishId, visualElapsed);
    if (lockedTarget) {
      const lockX = lockedTarget.x * width;
      const lockY = lockedTarget.y * height;
      const lockPulse = (Math.sin(frame * 0.14) + 1) / 2;
      ctx.save();
      ctx.translate(lockX, lockY);
      ctx.strokeStyle = "#69ffad";
      ctx.lineWidth = 2.5;
      ctx.shadowColor = "#39ff9b";
      ctx.shadowBlur = 12 + lockPulse * 8;
      ctx.beginPath();
      ctx.arc(0, 0, 23 + lockPulse * 4, 0.18, Math.PI * 0.82);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(0, 0, 23 + lockPulse * 4, Math.PI + 0.18, Math.PI * 1.82);
      ctx.stroke();
      ctx.fillStyle = "#69ffad";
      ctx.font = "bold 10px system-ui";
      ctx.textAlign = "center";
      ctx.fillText("LOCK", 0, -31);
      ctx.restore();
    }
    ctx.save();
    ctx.translate(target.x, target.y);
    ctx.globalAlpha = 0.9;
    ctx.strokeStyle = aimTarget
      ? (aimTarget.kind === "golden_fish" ? "#ffe08a" : "#8dffc1")
      : "rgba(220,250,255,.95)";
    ctx.lineWidth = 1.5;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.arc(0, 0, aimReticleRadius(frame), 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(-17, 0);
    ctx.lineTo(-7, 0);
    ctx.moveTo(7, 0);
    ctx.lineTo(17, 0);
    ctx.moveTo(0, -17);
    ctx.lineTo(0, -7);
    ctx.moveTo(0, 7);
    ctx.lineTo(0, 17);
    ctx.stroke();
    ctx.fillStyle = "#fff0b8";
    ctx.beginPath();
    ctx.arc(0, 0, 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    const now = Date.now();
    for (let i = feedbackEffects.length - 1; i >= 0; i -= 1) {
      const effect = feedbackEffects[i];
      const progress = (now - effect.createdAt) / 720;
      if (progress >= 1) {
        feedbackEffects.splice(i, 1);
        continue;
      }
      const tones = {
        warning: "#ffd166", muted: "#e6f5ff", hazard: "#ff8b8b",
        shark: "#70eaff", scorpion: "#d9a0ff", bomb: "#ff9b55",
        gold: "#ffe08a", reward: "#b8ffd0",
      };
      ctx.save();
      ctx.globalAlpha = Math.max(0, 1 - progress);
      if (effect.impact) {
        const impactColors = {
          hazard: "#ff8b8b", shark: "#70eaff", scorpion: "#d9a0ff",
          bomb: "#ff9b55", gold: "#ffe08a", reward: "#b8ffd0",
        };
        const impactColor = effect.entityKind &&
          ["fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"].includes(effect.entityKind)
          ? impactColorForEntity(effect.entityKind)
          : impactColors[effect.tone] || "#b8ffd0";
        const burst = impactBurstMotion(progress);
        const impactX = effect.x * width;
        const impactY = effect.y * height;
        // Thin, flattened water ripples spread around each confirmed catch.
        ctx.save();
        ctx.translate(impactX, impactY);
        ctx.strokeStyle = "#a8efff";
        ctx.lineCap = "round";
        for (let ring = 0; ring < 3; ring += 1) {
          const ripple = impactWaterRipple(progress, ring);
          if (ripple.alpha <= 0) continue;
          ctx.globalAlpha = ripple.alpha;
          ctx.lineWidth = Math.max(0.5, ripple.lineWidth);
          ctx.beginPath();
          // True elliptical rings spread through the water instead of
          // stretching a circle with the canvas transform.
          ctx.ellipse(0, 0, ripple.radiusX, ripple.radiusY, 0, 0, Math.PI * 2);
          ctx.stroke();
        }
        // A brief cyan shimmer sits at the impact point and fades with the hit.
        const shimmer = ctx.createRadialGradient(0, 0, 1, 0, 0, burst.glowRadius);
        shimmer.addColorStop(0, "rgba(224,255,255,0.72)");
        shimmer.addColorStop(0.42, "rgba(105,224,255,0.24)");
        shimmer.addColorStop(1, "rgba(105,224,255,0)");
        ctx.globalAlpha = burst.coreAlpha;
        ctx.fillStyle = shimmer;
        ctx.beginPath();
        ctx.arc(0, 0, burst.glowRadius, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        if (effect.entityKind === "bomb") {
          const blast = bombExplosionMotion(progress);
          ctx.save();
          // A soft dark plume trails the hot blast, while twelve tapered rays
          // make the detonation read clearly even on a small phone screen.
          ctx.globalAlpha = blast.smokeAlpha;
          ctx.fillStyle = "#526477";
          ctx.beginPath();
          ctx.arc(impactX, impactY, blast.smokeRadius, 0, Math.PI * 2);
          ctx.fill();
          ctx.globalAlpha = blast.alpha;
          ctx.save();
          ctx.translate(impactX, impactY);
          for (let ray = 0; ray < 12; ray += 1) {
            ctx.save();
            ctx.rotate((Math.PI * 2 * ray) / 12 + 0.08);
            ctx.strokeStyle = ray % 2 === 0 ? "#fff0a6" : "#ff7a32";
            ctx.lineWidth = ray % 3 === 0 ? 3 : 1.8;
            ctx.beginPath();
            ctx.moveTo(blast.rayInner, 0);
            ctx.lineTo(blast.rayOuter, 0);
            ctx.stroke();
            ctx.restore();
          }
          ctx.restore();
          ctx.strokeStyle = "#ffb347";
          ctx.lineWidth = blast.ringWidth;
          ctx.shadowColor = "#ff5b24";
          ctx.shadowBlur = 12 * (1 - progress);
          ctx.beginPath();
          ctx.arc(impactX, impactY, blast.radius, 0, Math.PI * 2);
          ctx.stroke();
          ctx.strokeStyle = "#fff0a6";
          ctx.lineWidth = Math.max(1, blast.ringWidth * 0.65);
          ctx.beginPath();
          ctx.arc(impactX, impactY, blast.innerRadius, 0, Math.PI * 2);
          ctx.stroke();
          if (blast.flashAlpha > 0) {
            ctx.globalAlpha = blast.flashAlpha;
            ctx.fillStyle = "#fff4c2";
            ctx.beginPath();
            ctx.arc(impactX, impactY, blast.coreRadius, 0, Math.PI * 2);
            ctx.fill();
          }
          ctx.restore();
        }
        // Two expanding shockwaves and a brief central flash create a punchier
        // arcade-style burst while remaining tied to the authoritative hit.
        ctx.strokeStyle = impactColor;
        ctx.lineWidth = Math.max(1, 3 * (1 - progress));
        ctx.globalAlpha = burst.outerAlpha;
        ctx.beginPath();
        ctx.arc(impactX, impactY, burst.outerRadius, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = burst.innerAlpha;
        ctx.lineWidth = Math.max(1, 2 * (1 - progress));
        ctx.beginPath();
        ctx.arc(impactX, impactY, burst.innerRadius, 0, Math.PI * 2);
        ctx.stroke();
        if (burst.coreAlpha > 0) {
          ctx.globalAlpha = burst.coreAlpha;
          ctx.fillStyle = "#fff4c2";
          ctx.shadowColor = impactColor;
          ctx.shadowBlur = burst.glowRadius;
          ctx.beginPath();
          ctx.arc(impactX, impactY, 3 + burst.glowRadius * 0.18, 0, Math.PI * 2);
          ctx.fill();
          ctx.shadowBlur = 0;
        }
        ctx.globalAlpha = Math.max(0, 1 - progress);
        // The hit entity briefly shrinks, rises and spins away before fading.
        if (effect.entityKind && Number.isFinite(effect.entityRadius)) {
          const pop = entityDespawnMotion(progress);
          const popRadius = Number.isFinite(effect.entityRadius) ? effect.entityRadius : 0.02;
          const popSize = Math.max(22, Math.min(58, popRadius * Math.min(width, height) * 2.2));
          ctx.save();
          ctx.globalAlpha = pop.alpha;
          ctx.translate(effect.x * width, effect.y * height - pop.lift);
          ctx.rotate(pop.rotation);
          ctx.scale(pop.scaleX, pop.scaleY);
          if (["shark", "scorpion", "strong_scorpion", "bomb"].includes(effect.entityKind)) {
            drawArcadeHazard(ctx, effect.entityKind, popSize, frame);
          }
          ctx.restore();
        }
        // Twelve short sparks radiate from the confirmed hit location.
        ctx.fillStyle = impactColor;
        for (let particle = 0; particle < 12; particle += 1) {
          const point = impactParticlePosition(effect, particle, progress);
          const particleSize = Math.max(1, 3.5 * (1 - progress));
          ctx.beginPath();
          ctx.arc(point.x * width, point.y * height, particleSize, 0, Math.PI * 2);
          ctx.fill();
        }
        // Confirmed coin rewards scatter as small spinning gold tokens.
        if (Number.isSafeInteger(effect.rewardAmount) && effect.rewardAmount > 0) {
          for (let coin = 0; coin < 8; coin += 1) {
            const token = rewardCoinPosition(effect, coin, progress);
            const coinX = token.x * width;
            const coinY = token.y * height;
            ctx.save();
            ctx.globalAlpha = token.alpha;
            ctx.translate(coinX, coinY);
            ctx.scale(token.scale, token.scale * (0.72 + Math.abs(Math.cos(progress * Math.PI * 5 + coin)) * 0.28));
            ctx.fillStyle = "#ffd34f";
            ctx.strokeStyle = "#fff0a8";
            ctx.lineWidth = 1.5;
            ctx.shadowColor = "#ffcf43";
            ctx.shadowBlur = 7;
            ctx.beginPath();
            ctx.arc(0, 0, 5.2, 0, Math.PI * 2);
            ctx.fill();
            ctx.stroke();
            ctx.shadowBlur = 0;
            ctx.fillStyle = "#9b6814";
            ctx.font = "bold 6px system-ui";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText("E", 0, 0.3);
            ctx.restore();
          }
        }
      }
      const rewardPopup = Number.isSafeInteger(effect.rewardAmount) && effect.rewardAmount > 0
        ? rewardPopupMotion(progress)
        : null;
      ctx.globalAlpha = rewardPopup ? rewardPopup.alpha : Math.max(0, 1 - progress);
      ctx.font = rewardPopup ? "900 19px system-ui" : "bold 16px system-ui";
      ctx.textAlign = "center";
      ctx.shadowColor = rewardPopup ? "#ffe08a" : "rgba(0,0,0,.65)";
      ctx.shadowBlur = rewardPopup ? 12 : 5;
      ctx.fillStyle = rewardPopup ? "#fff0a8" : tones[effect.tone];
      const popupY = effect.y * height - (rewardPopup ? rewardPopup.lift : progress * 34);
      if (rewardPopup) {
        ctx.translate(effect.x * width, popupY);
        ctx.scale(rewardPopup.scale, rewardPopup.scale);
        ctx.fillText(effect.label, 0, 0);
      } else {
        ctx.fillText(effect.label, effect.x * width, popupY);
      }
      ctx.restore();
    }
    for (let i = projectiles.length - 1; i >= 0; i -= 1) {
      const shot = projectiles[i];
      const duration = Number.isFinite(shot.durationMs) ? shot.durationMs : 180;
      const progress = Math.min(1, (now - shot.createdAt) / duration);
      if (progress >= 1) {
        projectiles.splice(i, 1);
        continue;
      }
      const origin = shot.origin
        ? { x: shot.origin.x * width, y: shot.origin.y * height }
        : cannon;
      const point = projectilePoint(origin, { x: shot.x * width, y: shot.y * height }, progress);
      ctx.save();
      ctx.globalAlpha = 0.72 * (1 - progress);
      const trail = ctx.createLinearGradient(origin.x, origin.y, point.x, point.y);
      trail.addColorStop(0, "rgba(255,209,102,0)");
      trail.addColorStop(0.72, "rgba(255,209,102,.55)");
      trail.addColorStop(1, "rgba(255,245,190,.95)");
      ctx.strokeStyle = trail;
      ctx.lineWidth = 3 + (1 - progress) * 3;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(origin.x, origin.y);
      ctx.lineTo(point.x, point.y);
      ctx.stroke();
      const projectileGlow = projectileGlowMotion(progress);
      const comet = projectileCometMotion(progress);
      const travelX = point.x - origin.x;
      const travelY = point.y - origin.y;
      const travelLength = Math.max(1, Math.hypot(travelX, travelY));
      const unitX = travelX / travelLength;
      const unitY = travelY / travelLength;
      const normalX = -unitY;
      const normalY = unitX;
      const tailX = point.x - unitX * comet.tailLength;
      const tailY = point.y - unitY * comet.tailLength;
      ctx.globalAlpha = comet.alpha;
      ctx.strokeStyle = "#fff8d8";
      ctx.lineWidth = comet.width;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(tailX, tailY);
      ctx.lineTo(point.x, point.y);
      ctx.stroke();
      for (const side of [-1, 1]) {
        ctx.globalAlpha = comet.alpha * 0.72;
        ctx.fillStyle = side < 0 ? "#ffd166" : "#fff4b8";
        ctx.beginPath();
        ctx.arc(
          point.x - unitX * comet.tailLength * 0.58 + normalX * comet.spread * side,
          point.y - unitY * comet.tailLength * 0.58 + normalY * comet.spread * side,
          1.2 + (1 - progress) * 1.2,
          0,
          Math.PI * 2,
        );
        ctx.fill();
      }
      ctx.globalAlpha = projectileGlow.alpha;
      ctx.strokeStyle = "#fff4b8";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(point.x, point.y, projectileGlow.radius * 1.65, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = 1 - progress;
      ctx.shadowColor = "#fff0a8";
      ctx.shadowBlur = 18;
      ctx.fillStyle = "#fff0a8";
      ctx.beginPath();
      ctx.arc(point.x, point.y, 4 + (1 - progress) * 2, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
    frame += 1;
    frameHandle = requestFrame(render);
  };

  const shotClient = createShotCommandClient({
    endpoint: shotEndpoint,
    getInitData: () => telegram.initData || "",
  });

  // Do not accept shots until the authenticated account state is known.
  let balanceReady = false;
  let accountRestricted = false;
  let balanceRetryTimer = null;
  let balanceRetryAttempt = 0;
  let balanceLoadVersion = 0;

  // Load the authenticated balance on entry and after every established
  // multiplayer reconnect. A newer request supersedes any older in-flight
  // response so stale balances can never overwrite the latest server state.
  const invalidateBalanceRead = () => {
    // A pending balance GET may have captured the pre-shot balance. Invalidate
    // it before sending a shot so its delayed response cannot overwrite the
    // authoritative balance returned by the shot transaction.
    balanceLoadVersion += 1;
    if (balanceRetryTimer !== null) globalThis.clearTimeout(balanceRetryTimer);
    balanceRetryTimer = null;
  };

  const loadBalance = async () => {
    const requestVersion = ++balanceLoadVersion;
    if (balanceRetryTimer !== null) globalThis.clearTimeout(balanceRetryTimer);
    balanceRetryTimer = null;
    try {
      const result = await shotClient.getBalance();
      if (closed || requestVersion !== balanceLoadVersion) return;
      balanceRetryAttempt = 0;
      setAuthoritativeBalance(result.coins);
      balanceReady = true;
      accountRestricted = result.banned;
      if (accountRestricted) {
        message.textContent = "This player account is restricted. Shooting is disabled.";
      } else {
        message.textContent = "Account balance verified from the server.";
      }
    } catch (error) {
      if (closed || requestVersion !== balanceLoadVersion) return;
      message.textContent = balanceErrorMessage(error);
      if (error?.code !== "telegram_auth_required" &&
          error?.code !== "player_account_not_initialized" && balanceRetryAttempt < 4) {
        balanceRetryAttempt += 1;
        balanceRetryTimer = globalThis.setTimeout(loadBalance, balanceRetryDelay(balanceRetryAttempt));
      }
    }
  };
  loadBalance();

  const setStatus = (value) => {
    status.textContent = ({
      connecting: "Connecting to ocean…",
      authenticating: "Checking Telegram…",
      connected: "Multiplayer ocean connected",
      reconnecting: "Reconnecting…",
      disconnected: "Connection lost",
      stopped: "Game paused",
    })[value.state] || "Ocean status unavailable";
    status.dataset.state = value.state;
  };

  let hasConnectedOnce = false;
  const connection = connectFishWorld({
    url: worldSocket,
    getInitData: () => telegram.initData || "",
    onSnapshot(event) {
      try {
        const next = normalizeFishList(event.payload.fish);
        fish.clear();
        fishSpawnedAt.clear();
        fishRenderedAngles.clear();
        const snapshotTime = Date.now();
        for (const item of next) {
          fish.set(item.fish_id, item);
          fishSpawnedAt.set(item.fish_id, snapshotTime);
        }
        if (lockedFishId !== null && !fish.has(lockedFishId)) {
          lockedFishId = null;
          stopAutoFire();
        }
        updateLockButton();
        lastWorldMoveAt = Date.now();
        if (balanceReady && !accountRestricted) {
          message.textContent = "The shared ocean is ready. Tap the water to shoot.";
        }
        return true;
      } catch {
        if (balanceReady && !accountRestricted) {
          message.textContent = "Received an invalid ocean snapshot.";
        }
        return false;
      }
    },
    onEvent(event) {
      try {
        const shotFeedback = event.type === "shot_resolved"
          ? createWorldShotFeedback(event, fish, Date.now())
          : null;
        applyWorldEvent(fish, event);
        if (event.type === "fish_spawned") {
          const spawnedAt = Date.now();
          for (const item of event.payload.entities) fishSpawnedAt.set(item.fish_id, spawnedAt);
        } else if (event.type === "fish_removed") {
          for (const fishId of event.payload.fish_ids) fishSpawnedAt.delete(fishId);
        } else if (event.type === "shot_resolved" && event.payload.hit) {
          fishSpawnedAt.delete(event.payload.fish_id);
        }
        if (lockedFishId !== null && !fish.has(lockedFishId)) {
          lockedFishId = null;
          stopAutoFire();
          updateLockButton();
          message.textContent = "Locked target left the ocean. Choose another fish.";
        }
        if (shotFeedback) {
          feedbackEffects.push(shotFeedback);
          if (feedbackEffects.length > 20) feedbackEffects.shift();
          lastImpactAt = Date.now();
          soundController.playHit();
        }
        if (event.type === "fish_moved") lastWorldMoveAt = Date.now();
        return true;
      } catch {
        const errorMessage = worldEventErrorMessage(accountRestricted);
        if (errorMessage) message.textContent = errorMessage;
        return false;
      }
    },
    onStatus(value) {
      if (value.state === "connected") {
        if (shouldRefreshBalanceOnConnection(hasConnectedOnce, balanceReady)) loadBalance();
        hasConnectedOnce = true;
      }
      setStatus(value);
    },
  });

  const updateAmount = () => {
    const amount = clampShotAmount(amountInput.value);
    amountInput.value = String(amount);
    amountLabel.textContent = `${amount} virtual coins per shot`;
  };
  amountInput.addEventListener("input", updateAmount);
  updateAmount();

  const updateAim = (event) => {
    const rect = canvas.getBoundingClientRect();
    aim = {
      x: Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)),
    };
  };

  const handlePointerDown = (event) => {
    if (event.isPrimary === false) return;
    updateAim(event);
    // Keep the active touch captured so lifting a finger just outside the
    // canvas still completes the intended shot instead of dropping the tap.
    try {
      canvas.setPointerCapture?.(event.pointerId);
    } catch {
      // Pointer capture is an enhancement; ordinary pointer events still work.
    }
  };

  const fireAt = async (event) => {
    if (event.isPrimary === false) return;
    updateAim(event);
    if (!balanceReady) {
      message.textContent = "Please wait while your account is checked.";
      return;
    }
    if (accountRestricted) {
      message.textContent = "This player account is restricted. Shooting is disabled.";
      return;
    }
    const now = Date.now();
    if (now - lastShotAt < 180) return;
    lastShotAt = now;
    soundController.playShot();
    const shotElapsed = Math.min(0.2, Math.max(0, (now - lastWorldMoveAt) / 1000));
    const lockedAim = lockedAimPoint(fish, lockedFishId, shotElapsed);
    if (lockedFishId !== null && !lockedAim) lockedFishId = null;
    const assistedAim = lockedAim || assistedAimPoint(fish, aim, shotElapsed);
    const x = assistedAim.x;
    const y = assistedAim.y;
    const shotRect = canvas.getBoundingClientRect();
    const cannonBase = { x: shotRect.width / 2, y: shotRect.height - 28 };
    const shotOrigin = projectileMuzzleOrigin(cannonBase, cannonAngle);
    const shotTarget = { x: x * shotRect.width, y: y * shotRect.height };
    projectiles.push({
      x, y, createdAt: now,
      origin: { x: shotOrigin.x / shotRect.width, y: shotOrigin.y / shotRect.height },
      durationMs: projectileTravelDuration(shotOrigin, shotTarget),
    });
    message.textContent = "Shot sent to the shared ocean…";
    invalidateBalanceRead();
    try {
      const result = await shotClient.fire({ x, y, amount: clampShotAmount(amountInput.value) });
      // A reconnect may have started another balance read while the shot was
      // in flight. Invalidate it again before applying the committed result.
      invalidateBalanceRead();
      if (result.error === "player_banned") accountRestricted = true;
      if (Number.isSafeInteger(result.coins) && result.coins >= 0) {
        setAuthoritativeBalance(result.coins);
      }
      message.textContent = shotResultMessage(result);
      // Confirmed hits are animated from the shared world event so every
      // connected player sees one identical impact instead of a local duplicate.
      if (!result.hit) {
        feedbackEffects.push(createShotFeedbackEffect(result, x, y, Date.now()));
        if (feedbackEffects.length > 20) feedbackEffects.shift();
      }
    } catch (error) {
      if (error?.code === "player_banned") accountRestricted = true;
      message.textContent = shotErrorMessage(error);
      // The request may have committed even if its response was lost. Refresh
      // the private balance instead of trusting a possibly stale local value.
      if (!accountRestricted) loadBalance();
    }
  };
  const lockButton = root.querySelector("#lock-button");
  const autoButton = root.querySelector("#auto-button");
  let autoFireTimer = null;
  const stopAutoFire = () => {
    if (autoFireTimer !== null) globalThis.clearInterval(autoFireTimer);
    autoFireTimer = null;
    if (autoButton) {
      autoButton.textContent = "AUTO";
      autoButton.setAttribute("aria-pressed", "false");
    }
  };
  const updateLockButton = () => {
    if (!lockButton) return;
    const active = lockedFishId !== null;
    lockButton.textContent = active ? "Unlock" : "LOCK";
    lockButton.setAttribute("aria-pressed", String(active));
  };
  const toggleLock = () => {
    if (lockedFishId !== null) {
      lockedFishId = null;
      stopAutoFire();
      message.textContent = "Target lock released.";
      updateLockButton();
      return;
    }
    const elapsed = Math.min(0.2, Math.max(0, (Date.now() - lastWorldMoveAt) / 1000));
    const target = findAimTarget(fish, aim, elapsed);
    if (!target) {
      message.textContent = "Aim at a fish first, then press LOCK.";
      return;
    }
    lockedFishId = target.fishId;
    message.textContent = "Target locked. FIRE to track and shoot this fish.";
    updateLockButton();
  };
  lockButton?.addEventListener("click", toggleLock);
  updateLockButton();
  const toggleAutoFire = () => {
    if (autoFireTimer !== null) {
      stopAutoFire();
      message.textContent = "Automatic shooting stopped.";
      return;
    }
    if (lockedFishId === null || !fish.has(lockedFishId)) {
      message.textContent = "Lock a fish before enabling AUTO.";
      return;
    }
    if (!balanceReady || accountRestricted || closed) {
      message.textContent = "AUTO is unavailable until your account is ready.";
      return;
    }
    autoButton.textContent = "STOP AUTO";
    autoButton.setAttribute("aria-pressed", "true");
    message.textContent = "AUTO is active. Shooting at the locked target.";
    autoFireTimer = globalThis.setInterval(() => {
      if (closed || lockedFishId === null || !fish.has(lockedFishId) ||
          !balanceReady || accountRestricted || root.hidden === true) {
        stopAutoFire();
        return;
      }
      const rect = canvas.getBoundingClientRect();
      fireAt({
        clientX: rect.left + aim.x * rect.width,
        clientY: rect.top + aim.y * rect.height,
      });
    }, 300);
  };
  autoButton?.addEventListener("click", toggleAutoFire);
  const fireButton = root.querySelector("#fire-button");
  const fireFromButton = () => {
    const rect = canvas.getBoundingClientRect();
    fireAt({ clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2 });
  };
  canvas.addEventListener("pointerdown", handlePointerDown);
  canvas.addEventListener("pointermove", updateAim);
  canvas.addEventListener("pointerup", fireAt);
  fireButton?.addEventListener("click", fireFromButton);
  const handleVisibilityChange = () => {
    if (root.hidden === true) {
      if (frameHandle !== null) cancelFrame?.(frameHandle);
      frameHandle = null;
      return;
    }
    if (!closed && frameHandle === null) frameHandle = requestFrame(render);
  };
  root.addEventListener?.("visibilitychange", handleVisibilityChange);
  if (root.hidden !== true) frameHandle = requestFrame(render);

  return {
    close() {
      if (closed) return;
      closed = true;
      if (balanceRetryTimer !== null) globalThis.clearTimeout(balanceRetryTimer);
      balanceRetryTimer = null;
      stopAutoFire();
      connection.close();
      if (frameHandle !== null) cancelFrame?.(frameHandle);
      globalThis.removeEventListener?.("resize", resize);
      root.removeEventListener?.("visibilitychange", handleVisibilityChange);
      canvas.removeEventListener("pointerdown", handlePointerDown);
      canvas.removeEventListener("pointermove", updateAim);
      canvas.removeEventListener("pointerup", fireAt);
      fireButton?.removeEventListener("click", fireFromButton);
      lockButton?.removeEventListener("click", toggleLock);
      autoButton?.removeEventListener("click", toggleAutoFire);
      soundButton?.removeEventListener("click", toggleSound);
      soundController.close();
      amountInput.removeEventListener("input", updateAmount);
    },
  };
}
