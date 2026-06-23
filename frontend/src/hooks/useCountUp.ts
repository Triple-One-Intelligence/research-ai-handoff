// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useRef, useState } from 'react';

/**
 * Smoothly animates a displayed integer up (or down) to `target` over `durationMs`,
 * easing out. Used for the right-panel count badges so the number visibly ticks up
 * to the real total instead of snapping in (or showing a capped "500+"). Each new
 * target re-animates from whatever is currently shown. Honours reduced-motion and
 * skips the animation for tiny deltas so small counts don't shimmer.
 */
export function useCountUp(target: number, durationMs = 700): number {
  const [value, setValue] = useState(target);
  // Track the latest rendered value so a target change animates from where we are.
  const valueRef = useRef(target);
  valueRef.current = value;

  useEffect(() => {
    const from = valueRef.current;
    const prefersReduced =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    if (prefersReduced || durationMs <= 0 || Math.abs(target - from) <= 1) {
      setValue(target);
      return;
    }

    let raf = 0;
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3); // easeOutCubic
      setValue(Math.round(from + (target - from) * eased));
      if (t < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, durationMs]);

  return value;
}
