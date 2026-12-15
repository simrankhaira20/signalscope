export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="error-state">
      <div>{message}</div>
      <button className="pill-button" style={{ marginTop: 10 }} onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}
