import { gsap } from "gsap";

// The card that moves is a copy on top of the page, so no scrolling tile can clip it.
export function lift(card: HTMLElement) {
  const box = card.getBoundingClientRect();
  const ghost = card.cloneNode(true) as HTMLElement;
  ghost.setAttribute("aria-hidden", "true");
  ghost.inert = true;
  ghost.removeAttribute("data-id");
  ghost.querySelector("select")?.removeAttribute("aria-label");
  const select = card.querySelector("select");
  if (select) ghost.querySelector("select")!.value = select.value;
  ghost.style.setProperty("--band", getComputedStyle(card).getPropertyValue("--band"));
  Object.assign(ghost.style, {
    position: "fixed",
    left: `${box.left}px`,
    top: `${box.top}px`,
    width: `${box.width}px`,
    margin: "0",
    zIndex: "50",
    pointerEvents: "none",
  });
  document.body.append(ghost);
  return ghost;
}

/** Fly the copy onto the real card, then show the real one. */
export function land(ghost: HTMLElement, card: HTMLElement | null) {
  if (!card) return ghost.remove();
  card.scrollIntoView({ block: "nearest", inline: "nearest" });
  const box = card.getBoundingClientRect();
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  card.style.opacity = "0"; // not hidden: that would drop the keyboard focus
  gsap.to(ghost, {
    x: box.left - parseFloat(ghost.style.left),
    y: box.top - parseFloat(ghost.style.top),
    width: box.width,
    rotation: 0,
    scale: 1,
    duration: still ? 0 : 0.65,
    ease: "expo.inOut",
    onComplete: () => {
      ghost.remove();
      card.style.opacity = "";
    },
  });
}

/** Mouse drags the card anywhere; a finger drags its handle, so swipes still scroll. */
export function drag(
  event: React.PointerEvent<HTMLElement>,
  over: (stage: string) => void,
  drop: (stage: string, ghost: HTMLElement) => void,
) {
  const target = event.target as Element;
  if (event.button !== 0 || target.closest("a, select, button")) return;
  if (event.pointerType !== "mouse" && !target.closest(".grip")) return;
  event.preventDefault();
  const card = event.currentTarget;
  const start = { x: event.clientX, y: event.clientY };
  let ghost: HTMLElement | null = null;
  const stageAt = (e: PointerEvent) =>
    document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>("[data-stage]")?.dataset.stage ?? "";

  const move = (e: PointerEvent) => {
    const x = e.clientX - start.x;
    const y = e.clientY - start.y;
    if (!ghost) {
      if (Math.hypot(x, y) < 6) return;
      ghost = lift(card);
      card.classList.add("lifted");
      gsap.to(ghost, { rotation: -4, scale: 1.06, duration: 0.25, ease: "back.out(3)" });
    }
    gsap.set(ghost, { x, y });
    over(stageAt(e));
    // Near an edge, bring the rest of the board to the finger.
    if (e.clientY > innerHeight - 90) scrollBy(0, 14);
    else if (e.clientY < 70) scrollBy(0, -14);
  };
  const end = (e: PointerEvent) => {
    removeEventListener("pointermove", move);
    removeEventListener("pointerup", end);
    removeEventListener("pointercancel", end);
    card.classList.remove("lifted");
    over("");
    if (!ghost) return;
    const stage = e.type === "pointerup" ? stageAt(e) : "";
    if (stage && stage !== card.closest<HTMLElement>("[data-stage]")?.dataset.stage) drop(stage, ghost);
    else land(ghost, card);
  };
  addEventListener("pointermove", move);
  addEventListener("pointerup", end);
  addEventListener("pointercancel", end);
}
