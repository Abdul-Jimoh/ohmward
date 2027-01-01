// Which cut the first screen shows, what it asks, and the words it uses. No page in here, so it can be tested on its own:
//     node --test site/
//
// A cut: {id, place, started, estimate, estimateAt, chances: {"3": 65, "4": 54, "6": 51}, at}. Times are ISO text. chances are ours,
// in whole percent, for the lines it hadn't passed when they were sealed at `at`.

export const LINES = [3, 4, 6];
export const SURE = 70; // below this either way we don't take a side

const hour = 3600e3;
export const ageOf = (cut, now) => Date.parse(now) - Date.parse(cut.started);
export const isSure = (p) => p != null && (p >= SURE || p <= 100 - SURE);

/** The lines a cut hasn't passed yet. */
export const ahead = (cut, now) => LINES.filter((h) => ageOf(cut, now) < h * hour);

/** The line to ask about: 4 hours wherever we have an answer for it, and otherwise the next one. null once 6 hours have passed. */
export function question(cut, now) {
  const left = ahead(cut, now);
  return left.includes(4) && isSure(cut.chances?.[4]) ? 4 : left[0] ?? null;
}

/** What we say about one line. Nothing stronger than the first two unless we're at least 70% sure. */
export function words(percent, line, age) {
  if (percent == null) return "No answer yet";
  if (percent >= SURE) return `Likely to last past ${line} hours`;
  if (percent <= 100 - SURE) return `Likely back within ${line} hours`;
  return age < hour ? "Too early to say" : "Could go either way";
}

/** The line we have an answer for when we have none for the one being asked about, or null. The screen says it in a second sentence. */
export function also(cut, now) {
  return isSure(cut.chances?.[question(cut, now)]) ? null : ahead(cut, now).find((h) => isSure(cut.chances?.[h])) ?? null;
}

/** How useful our answers are to somebody with a fridge: an answer about 4 hours, then about the line being asked, then about another.
 *  Being surer counts after that. */
export function usefulness(cut, now) {
  const asked = question(cut, now), other = also(cut, now);
  const best = isSure(cut.chances?.[asked]) ? asked : other;
  if (best == null) return 0;
  return (best === 4 ? 300 : best === asked ? 200 : 100) + Math.abs(cut.chances[best] - 50);
}

/** {cut, why, live}. why: "yours", "answer" or "replay". With a replay, `live` lists every open cut, to go under it. */
export function choose(open, now, saved = null) {
  const live = open.filter((c) => ahead(c, now).length);
  const mine = saved && open.find((c) => c.district === saved);
  if (mine) return { cut: mine, why: "yours", live: open.filter((c) => c !== mine) };
  const ranked = live.map((c) => [usefulness(c, now), c]).filter(([u]) => u > 0)
    .sort(([a, x], [b, y]) => b - a || Date.parse(y.started) - Date.parse(x.started));
  if (ranked.length) return { cut: ranked[0][1], why: "answer", live: open.filter((c) => c !== ranked[0][1]) };
  return { cut: null, why: "replay", live: open };
}

/** How misted a shelf is, 0 to 1: most at 50%, never quite gone while the question is open, none once it's settled. */
export const mist = (percent, settled) => settled ? 0 : percent == null ? 1 : 1 - 0.92 * Math.abs(percent - 50) / 50;

/** Which side of a line the company's own time falls: "longer", "within", or null without one. */
export const companySide = (cut, line) =>
  cut.estimate ? (Date.parse(cut.estimate) - Date.parse(cut.started) > line * hour ? "longer" : "within") : null;

export function span(ms) {
  const m = Math.floor(ms / 60e3), h = Math.floor(m / 60);
  return h ? `${h} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`;
}
