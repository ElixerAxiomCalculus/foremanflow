import { type RefObject, useCallback, useEffect, useState, useSyncExternalStore } from "react";

/** Whether a media query holds now. */
export const useWide = (query: string) =>
  useSyncExternalStore(
    useCallback(
      (tell) => {
        const media = matchMedia(query);
        media.addEventListener("change", tell);
        return () => media.removeEventListener("change", tell);
      },
      [query],
    ),
    () => matchMedia(query).matches,
  );
export const useStill = () => useWide("(prefers-reduced-motion: reduce)");

export function useSize(ref: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    if (!ref.current) return;
    const watch = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize({ width: Math.round(width), height: Math.round(height) });
    });
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, [ref]);
  return size;
}
