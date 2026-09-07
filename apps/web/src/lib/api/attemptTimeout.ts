// Transport ceilings do not extend the server's research execution budget.
export const BROWSER_ATTEMPT_TIMEOUT_MS = 150_000;

export function attemptTimeoutMs(value: string | undefined): number {
  if (value === undefined) return 65_000;
  if (!/^[0-9]+$/.test(value)) throw new Error("Invalid attempt timeout");
  const seconds = Number(value);
  if (!Number.isInteger(seconds) || seconds < 65 || seconds > 140) {
    throw new Error("Invalid attempt timeout");
  }
  return seconds * 1000;
}
