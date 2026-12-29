/* Decides the tier from measurements: fall quickly, climb cautiously, back off after a failed climb. */
const FLOOR_KBPS = [0, 0, 45, 130, 320]; // estimated bandwidth below which a video tier cannot hold

export function createController({ start = 2, ceiling = 4 } = {}) {
  let tier = Math.min(start, ceiling), bad = 0, good = 0, patience = 3, sinceClimb = Infinity;
  return {
    get tier() { return tier; },
    setCeiling(value) { ceiling = value; if (tier > ceiling) tier = ceiling; good = bad = 0; return tier; },
    /* sample: { loss: 0..1, rtt: ms, available: kbps or null } */
    feed({ loss = 0, rtt = 0, available = null }) {
      sinceClimb++;
      const starved = tier >= 2 && available != null && available < FLOOR_KBPS[tier];
      const severe = loss > 0.25 || rtt > 2500;
      if (severe || starved || loss > 0.09 || rtt > 900) {
        good = 0;
        if (++bad >= 2 || severe) {
          if (sinceClimb <= 6) patience = Math.min(patience * 2, 48);
          tier = Math.max(0, tier - (severe ? 2 : 1));
          bad = 0;
        }
      } else if (loss < 0.03 && rtt < 500) {
        bad = 0;
        if (++good >= patience && tier < ceiling) { tier++; good = 0; sinceClimb = 0; }
        if (sinceClimb > 30) patience = 3;
      } else {
        bad = good = 0; // in between: hold steady
      }
      return tier;
    },
  };
}
