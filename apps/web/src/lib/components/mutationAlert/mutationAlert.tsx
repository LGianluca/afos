import type { MutationErrorState } from "@/lib/api/afosApiClient";

export function MutationAlert({ error, onRetry }: {
  error: MutationErrorState | null;
  onRetry?: () => void;
}) {
  if (!error) return null;
  return (
    <div role="alert">
      <p>{error.message}</p>
      {error.retryable && onRetry ? <button type="button" onClick={onRetry}>Riprova</button> : null}
    </div>
  );
}
