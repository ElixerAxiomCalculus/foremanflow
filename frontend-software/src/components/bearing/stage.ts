import { hasWebgl } from "@/app/webgl";
import { useTheme } from "@/app/theme";
import type { Engine } from "./engine";

/** Length of the assembly in seconds. */
export const BUILD = 1.6;

export interface SlotProps {
  /** Turns of the balls in radians a second. */
  speed?: number;
  /** Screen pixels in one dot of the picture. */
  cell?: number;
  fps?: number;
  follow?: boolean;
  /** Balls in the bearing, up to 11; the setup guide adds one at each step. */
  balls?: number;
}
interface Slot {
  el: HTMLElement;
  props: SlotProps;
}
interface Place {
  x: number;
  y: number;
  size: number;
}

const TRAVEL = 950;
/** Radius of the outer ring as a share of the picture's width; the pen draws its circle there. */
export const RIM = 1.45 / 3.05;
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const ease = (t: number) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);
const placeOf = (el: Element): Place => {
  const r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2, size: Math.min(r.width, r.height) };
};

/** Keeps the only bearing. It rests inside the slot of the page and travels in a layer above all pages. */
class Stage {
  readonly host = document.createElement("div");
  private layer: HTMLElement | null = null;
  private slots: Slot[] = [];
  private engine: Engine | null = null;
  private loading: Promise<Engine | null> | null = null;
  private frame = 0;
  private beat = 0;
  private gone = 0;
  private seen = true;
  private held = false;
  private listeners = new Set<() => void>();
  private watchSize = new ResizeObserver(() => this.rests && this.draw());
  private watchSeen = new IntersectionObserver((all) => (this.seen = all.at(-1)!.isIntersecting));
  broken = !hasWebgl();

  constructor() {
    this.host.style.cssText = "position:absolute;opacity:0;transition:opacity 260ms linear";
    this.watchSize.observe(this.host);
    this.watchSeen.observe(this.host);
    addEventListener("pointermove", (e) => {
      if (this.engine && this.active?.props.follow && !still()) this.engine.pointer = { x: e.clientX / innerWidth - 0.5, y: e.clientY / innerHeight - 0.5 };
    });
    useTheme.subscribe(({ theme }) => {
      this.engine?.paint(theme);
      this.draw();
    });
  }

  subscribe = (tell: () => void) => {
    this.listeners.add(tell);
    return () => this.listeners.delete(tell);
  };
  private tell() {
    this.listeners.forEach((l) => l());
  }

  get active(): Slot | undefined {
    return this.slots.at(-1);
  }
  private get rests() {
    return !!this.active && this.host.parentElement === this.active.el;
  }

  setLayer(layer: HTMLElement | null) {
    this.layer = layer;
  }

  load() {
    this.loading ??= this.broken
      ? Promise.resolve(null)
      : import("./engine")
          .then(({ Engine }) => {
            this.engine = new Engine(useTheme.getState().theme);
            this.engine.canvas.addEventListener("webglcontextlost", () => this.fail());
            this.host.append(this.engine.canvas);
            return this.engine;
          })
          .catch(() => this.fail());
    return this.loading;
  }
  private fail() {
    this.broken = true;
    this.engine = null;
    this.stop();
    this.host.remove();
    this.tell();
    return null;
  }

  enter(slot: Slot) {
    this.slots.push(slot);
    this.tell();
    void this.load().then(() => this.active === slot && !this.held && this.go());
  }
  change(slot: Slot) {
    if (this.active === slot && this.rests) this.rest();
  }
  leave(slot: Slot) {
    if (this.host.parentElement === slot.el) this.lift(placeOf(slot.el));
    this.slots = this.slots.filter((s) => s !== slot);
    this.tell();
    clearTimeout(this.gone);
    // The next page places its slot a moment later; without one the bearing goes.
    this.gone = window.setTimeout(() => {
      if (this.active) return this.held || this.rests || this.go();
      if (!this.held) this.hide();
    }, 700);
  }

  /** Takes the bearing out of its slot into the layer, at the same place. */
  private lift({ x, y, size }: Place) {
    this.stop();
    if (!this.layer) return;
    if (this.host.parentElement !== this.layer) this.layer.append(this.host);
    Object.assign(this.host.style, { left: `${x - size / 2}px`, top: `${y - size / 2}px`, width: `${size}px`, height: `${size}px` });
  }
  private hide() {
    this.stop();
    this.host.style.opacity = "0";
  }
  private stop() {
    cancelAnimationFrame(this.frame);
    clearInterval(this.beat);
  }
  private draw(size = Math.min(this.host.clientWidth, this.host.clientHeight)) {
    if (size) this.engine?.draw(size);
  }

  /** Moves to the slot of the page: along a curve, or at once when it was not visible. */
  go(time = TRAVEL) {
    const { active, engine } = this;
    if (!active || !engine || this.rests) return;
    clearTimeout(this.gone);
    const visible = this.host.parentElement === this.layer && this.host.style.opacity === "1";
    if (!visible || still()) return this.rest();
    this.stop();
    const from = placeOf(this.host);
    engine.cell = active.props.cell ?? 1;
    engine.speed = 3.2;
    const begin = performance.now();
    const step = () => {
      if (this.active !== active) return;
      const t = Math.min(1, (performance.now() - begin) / time);
      const p = ease(t);
      // The page may scroll or grow meanwhile, so the end is read again.
      const to = placeOf(active.el);
      const bend = Math.min(170, Math.hypot(to.x - from.x, to.y - from.y) * 0.28);
      const across = Math.atan2(to.y - from.y, to.x - from.x) - Math.PI / 2;
      const lift = Math.sin(Math.PI * p) * bend;
      if (t > 0.55) engine.speed = active.props.speed ?? 0.3;
      engine.move();
      this.lift({
        x: from.x + (to.x - from.x) * p + Math.cos(across) * lift,
        y: from.y + (to.y - from.y) * p + Math.sin(across) * lift,
        size: from.size + (to.size - from.size) * p,
      });
      this.draw();
      if (t < 1) this.frame = requestAnimationFrame(step);
      else this.rest();
    };
    this.frame = requestAnimationFrame(step);
  }

  /** Puts the bearing into its slot, where it turns at a low rate. */
  private rest() {
    const { active, engine } = this;
    if (!active || !engine) return;
    this.stop();
    const { speed = 0.3, cell = 1, fps = 12, follow, balls = 11 } = active.props;
    engine.count = balls;
    engine.speed = speed;
    engine.cell = cell;
    if (!follow) engine.pointer = { x: 0, y: 0 };
    if (this.host.parentElement !== active.el) active.el.append(this.host);
    Object.assign(this.host.style, { left: "0", top: "0", width: "100%", height: "100%" });
    this.draw();
    // Read once, so that a new bearing fades in.
    void this.host.offsetWidth;
    this.host.style.opacity = "1";
    if (still()) {
      engine.fill(1);
      return this.draw();
    }
    this.beat = window.setInterval(() => {
      if (!this.seen || document.hidden) return;
      engine.move();
      this.draw();
    }, 1000 / fps);
  }

  /** Holds the bearing for the preloader, which builds it in the middle of the window. */
  hold(on: boolean) {
    this.held = on;
  }
  /** Shows the assembly after `seconds`, at the given place. */
  show(place: Place, seconds: number) {
    const { engine } = this;
    if (!engine) return;
    this.lift(place);
    this.host.style.opacity = "1";
    engine.cell = this.active?.props.cell ?? 1;
    engine.build(seconds);
    this.draw();
  }
  /** Ends the preloader: the bearing goes to its slot, or away. */
  release(time?: number) {
    this.held = false;
    this.engine?.build(BUILD);
    if (this.active) this.go(time);
    else this.hide();
  }
}

export const stage = new Stage();
