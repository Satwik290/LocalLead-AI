"use client";

import { useGSAP } from "@gsap/react";
import { gsap } from "gsap";
import { useRef } from "react";

gsap.registerPlugin(useGSAP);

const WORDS = ["Find.", "Read.", "Prove.", "Score.", "You decide."];

/** What the product does, one colour per step, the same colours the agent's steps use. */
export function Hero() {
  const root = useRef<HTMLUListElement>(null);
  useGSAP(
    () => {
      gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
        gsap.from("li", { xPercent: -110, skewX: 18, duration: 0.9, ease: "expo.out", stagger: 0.12 });
      });
    },
    { scope: root },
  );
  return (
    <ul ref={root} className="hero">
      {WORDS.map((word) => (
        <li key={word}>{word}</li>
      ))}
    </ul>
  );
}
