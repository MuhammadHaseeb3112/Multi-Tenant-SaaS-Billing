/** Shown while a page's code (a lazy-loaded chunk) is downloading. */
export default function PageLoader() {
  return (
    <div className="page-loader" role="status" aria-live="polite">
      <span className="page-loader-spinner" aria-hidden />
      <span className="page-loader-text">Loading…</span>
    </div>
  );
}
