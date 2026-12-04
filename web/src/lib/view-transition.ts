/**
 * Progressive enhancement wrapper for the View Transitions API.
 * Falls back immediately when unsupported or when reduced motion is preferred.
 */
export function runViewTransition(update: () => void): void {
  if (typeof document === "undefined") {
    update();
    return;
  }
  const prefersReduced =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const doc = document as Document & {
    startViewTransition?: (cb: () => void) => unknown;
  };

  if (!prefersReduced && typeof doc.startViewTransition === "function") {
    doc.startViewTransition(update);
  } else {
    update();
  }
}
