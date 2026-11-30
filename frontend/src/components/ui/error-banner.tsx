import { ApiClientError } from "@/lib/api-client";

interface ErrorBannerProps {
  error: unknown;
  onRetry?: () => void;
  className?: string;
}

export function ErrorBanner({ error, onRetry, className = "" }: ErrorBannerProps) {
  if (!error) return null;

  const isApiErr = error instanceof ApiClientError;
  const message = isApiErr
    ? error.message
    : error instanceof Error
      ? error.message
      : String(error);

  return (
    <div
      role="alert"
      className={`rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 ${className}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">Error</span>
            {isApiErr && (
              <span className="rounded bg-rose-100 px-1.5 py-0.5 font-mono text-xs text-rose-700">
                {error.errorCode}
                {error.status > 0 ? ` (${error.status})` : ""}
              </span>
            )}
          </div>
          <p>{message}</p>
          {isApiErr && error.fieldErrors.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-rose-700">
              {error.fieldErrors.map((fe, idx) => (
                <li key={`${fe}-${idx}`}>{fe}</li>
              ))}
            </ul>
          )}
          {isApiErr && error.traceId && (
            <p className="font-mono text-[11px] text-rose-600">Trace ID: {error.traceId}</p>
          )}
        </div>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="rounded-md border border-rose-300 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}
