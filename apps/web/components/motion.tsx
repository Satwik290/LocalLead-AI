"use client";

import { useGSAP } from "@gsap/react";
import { gsap } from "gsap";
import { useRef } from "react";

gsap.registerPlugin(useGSAP);

const MOVES = ".panel, .band, .agent-graph li, .stage-line li, .stops > li";

/** Blocks slide up as they arrive, including those that wait for data. */
export function Motion({ children, className }: { children: React.ReactNode; className: string }) {
  const root = useRef<HTMLElement>(null);
  useGSAP(
    () => {
      const media = gsap.matchMedia();
      media.add("(prefers-reduced-motion: no-preference)", () => {
        const seen = new WeakSet<Element>();
        // Not wrapped in contextSafe: inside matchMedia that nests a context in itself.
        const enter = () => {
          const fresh = [...root.current!.querySelectorAll(MOVES)].filter((n) => !seen.has(n));
          fresh.forEach((n) => seen.add(n));
          if (fresh.length)
            gsap.from(fresh, { y: 48, autoAlpha: 0, duration: 0.7, ease: "expo.out", stagger: 0.05, clearProps: "transform,opacity,visibility" });
        };
        const watch = new MutationObserver(enter);
        watch.observe(root.current!, { childList: true, subtree: true });
        enter();
        return () => watch.disconnect();
      });
    },
    { scope: root },
  );
  return (
    <main ref={root} className={className}>
      {children}
    </main>
  );
}
