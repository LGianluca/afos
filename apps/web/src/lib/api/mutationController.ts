import {
  toMutationErrorState,
  type MutationErrorState,
} from "./afosApiClient.ts";

export type RetryAction = () => Promise<void>;

export type MutationController = {
  run(action: () => Promise<void>): Promise<void>;
  isBusy(): boolean;
};

export function createMutationController(callbacks: {
  onBusy: (busy: boolean) => void;
  onError: (error: MutationErrorState | null) => void;
  onRetry: (retry: RetryAction | null) => void;
  onUnauthorized: () => void;
}): MutationController {
  let inFlight = false;
  async function run(action: () => Promise<void>) {
    if (inFlight) return;
    inFlight = true;
    callbacks.onBusy(true);
    callbacks.onError(null);
    callbacks.onRetry(null);
    try {
      await action();
    } catch (caught) {
      const error = toMutationErrorState(caught);
      callbacks.onError(error);
      callbacks.onRetry(error.retryable ? () => run(action) : null);
      if (error.kind === "UNAUTHORIZED") callbacks.onUnauthorized();
    } finally {
      inFlight = false;
      callbacks.onBusy(false);
    }
  }

  return { run, isBusy: () => inFlight };
}
