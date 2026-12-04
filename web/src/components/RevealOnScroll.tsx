import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface RevealOnScrollProps {
  children: ReactNode;
  className?: string;
  delayMs?: number;
  threshold?: number;
}

/**
 * Reveals its children with a smooth upward transition when scrolled into view,
 * matching CareerPath's IntersectionObserver reveal pattern with a safety fallback.
 */
export function RevealOnScroll({
  children,
  className,
  delayMs = 0,
  threshold = 0.1,
}: RevealOnScrollProps) {
  const ref = useRef<HTMLDivElement | null>(null);
  const doneRef = useRef(typeof IntersectionObserver === "undefined");
  const [visible, setVisible] = useState(
    () => typeof IntersectionObserver === "undefined",
  );

  useEffect(() => {
    const node = ref.current;
    if (!node || typeof IntersectionObserver === "undefined" || doneRef.current) {
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          doneRef.current = true;
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold },
    );
    observer.observe(node);

    const fallbackId = window.setTimeout(() => {
      if (!doneRef.current) {
        doneRef.current = true;
        setVisible(true);
      }
    }, 900);

    return () => {
      observer.disconnect();
      window.clearTimeout(fallbackId);
    };
  }, [threshold]);

  return (
    <div
      ref={ref}
      style={delayMs > 0 ? { transitionDelay: `${delayMs}ms` } : undefined}
      className={cn("reveal-section", visible && "vis", className)}
    >
      {children}
    </div>
  );
}
