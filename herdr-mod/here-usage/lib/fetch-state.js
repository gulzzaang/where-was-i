import { nextState } from "./state.js";
import { errorReport } from "./report.js";

export const NOT_FOUND_EXIT_CODE = 127;
export const NEVER_FETCHED = { report: null, lastGood: null, installed: null };

const messageOf = (error) => String(error?.message ?? error);

export const helperArgs = (p) => [...(p.args ?? [])];

export function fetchedState(prev, p, result, now) {
  if (result.code === NOT_FOUND_EXIT_CODE) return nextState(prev, null, false);
  return nextState(prev, p.parse(result.stdout, now), true);
}

export function crashedState(prev, p, error, now) {
  return { ...(prev ?? NEVER_FETCHED), report: errorReport(p.helper, messageOf(error), now) };
}
