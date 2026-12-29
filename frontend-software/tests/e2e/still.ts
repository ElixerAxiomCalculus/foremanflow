import type { Page } from "@playwright/test";

/** Waits for the short changes of colour, because halfway through they have no real contrast. */
export const still = (page: Page) =>
  page.evaluate(async () => {
    const short = () => document.getAnimations().filter((a) => a instanceof CSSTransition && a.playState === "running");
    for (let all = short(); all.length; all = short()) await Promise.allSettled(all.map((a) => a.finished));
  });
