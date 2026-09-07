// Transport ceilings do not extend the server's research execution budget.
export const BROWSER_ATTEMPT_TIMEOUT_MS = 150_000;
export const BROWSER_RESEARCH_ATTEMPT_TIMEOUT_MS = 380_000;
export const GENERATION_INTENT_HEADER = "X-AFOS-Generation-Intent";

export function browserAttemptTimeoutMs(intent: string): number {
  return intent === "opportunity_research"
    ? BROWSER_RESEARCH_ATTEMPT_TIMEOUT_MS : BROWSER_ATTEMPT_TIMEOUT_MS;
}

export function attemptTimeoutMs(value: string | undefined, research = false): number {
  if (value === undefined) return 65_000;
  if (!/^[0-9]+$/.test(value)) throw new Error("Invalid attempt timeout");
  const seconds = Number(value);
  if (!Number.isInteger(seconds) || seconds < 65 || seconds > (research ? 370 : 140)) {
    throw new Error("Invalid attempt timeout");
  }
  return seconds * 1000;
}
