export function ErrorBanner({ message }: { message: string }) {
  if (!message) return null;
  return (
    <div className="state-error" role="alert">
      <strong>Request failed</strong>
      <p>{message}</p>
    </div>
  );
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="state-empty">
      <strong>{title}</strong>
      <p>{detail}</p>
    </div>
  );
}
