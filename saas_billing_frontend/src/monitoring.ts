/**
 * Frontend error monitoring with Sentry.
 *
 * Off unless the app is built with VITE_SENTRY_DSN. Then the Sentry SDK is
 * loaded in its own chunk (so it never weighs on the first page load) and
 * reports go to /api/monitoring/sentry/ on this same origin; the backend
 * forwards them to Sentry. That keeps the Content-Security-Policy strict
 * (connect-src 'self').
 */
export function startMonitoring(): void {
  const dsn = import.meta.env.VITE_SENTRY_DSN;
  if (!dsn) {
    return;
  }

  void import("@sentry/react")
    .then((Sentry) => {
      Sentry.init({
        dsn,
        tunnel: "/api/monitoring/sentry/",
        environment: import.meta.env.MODE,
        release: import.meta.env.VITE_RELEASE || undefined,
      });
    })
    .catch((error: unknown) => {
      console.warn("Error monitoring could not start:", error);
    });
}
