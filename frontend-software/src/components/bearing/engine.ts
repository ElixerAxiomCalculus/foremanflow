import * as THREE from "three";
import { BUILD } from "./stage";

const BALLS = 11;
const PITCH = 1.0;
const BALL = 0.205;
const POSE = { x: 1.02, z: -0.42 };

const vertexShader = `
varying vec3 vNormal;
void main() {
  vNormal = normalize(normalMatrix * normal);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

// Ordered dithering: a pixel is light only when the shade beats its place in an 8 by 8 pattern.
const fragmentShader = `
uniform vec3 uLight;
uniform vec3 uDark;
uniform vec3 uRim;
uniform float uGain;
uniform float uFloor;
varying vec3 vNormal;
float bayer2(vec2 a) { a = floor(a); return fract(a.x / 2.0 + a.y * a.y * 0.75); }
float bayer4(vec2 a) { return bayer2(0.5 * a) * 0.25 + bayer2(a); }
float bayer8(vec2 a) { return bayer4(0.5 * a) * 0.25 + bayer2(a); }
void main() {
  vec3 n = normalize(vNormal);
  vec3 lamp = normalize(vec3(-0.55, 0.75, 0.6));
  float shade = pow(max(dot(n, lamp), 0.0), 1.35) * uGain + uFloor;
  shade += pow(max(dot(reflect(-lamp, n), vec3(0.0, 0.0, 1.0)), 0.0), 24.0);
  vec3 colour = shade > bayer8(gl_FragCoord.xy) + 0.008 ? uLight : uDark;
  if (n.z < 0.24) colour = uRim;
  gl_FragColor = vec4(colour, 1.0);
}`;

/** Colours go to the shader as they are, without colour management. */
const raw = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  return new THREE.Vector3((n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255);
};
const PALETTE = {
  dark: { light: "#f5f5f2", dark: "#0a0a0a", rim: "#f5f5f2", red: "#ff2b1c" },
  light: { light: "#ffffff", dark: "#0a0a0a", rim: "#0a0a0a", red: "#d3130b" },
};


type Theme = keyof typeof PALETTE;
const lathe = (points: [number, number][]) =>
  new THREE.LatheGeometry(points.map(([x, y]) => new THREE.Vector2(x, y)), 96).toNonIndexed();

/** Cross-sections of the two rings, each with a groove for the balls. */
function groove(from: number, side: 1 | -1): [number, number][] {
  const list: [number, number][] = [];
  for (let i = 0; i <= 8; i++) {
    const a = (-0.42 + (0.84 * i) / 8) * Math.PI;
    list.push([from + side * Math.cos(a) * 0.07, Math.sin(a) * 0.17]);
  }
  return list;
}
const H = 0.29;
const OUTER: [number, number][] = [[1.17, -H], [1.4, -H], [1.45, -H + 0.05], [1.45, H - 0.05], [1.4, H], [1.17, H], ...groove(1.17, 1).reverse(), [1.17, -H]];
const INNER: [number, number][] = [[0.6, -H], [0.83, -H], ...groove(0.83, -1), [0.83, H], [0.6, H], [0.55, H - 0.05], [0.55, -H + 0.05], [0.6, -H]];


const clamp = (v: number) => Math.min(1, Math.max(0, v));
const span = (t: number, from: number, to: number) => clamp((t - from) / (to - from));
const soft = (t: number) => t * t * (3 - 2 * t);
/** Lands, sinks in a little, and comes to rest. */
const drop = (t: number) => (t >= 1 ? 1 : 1 - Math.pow(1 - t, 3) * Math.cos(t * 7.5));

/** The one bearing: its scene, its renderer and its movement. */
export class Engine {
  readonly canvas = document.createElement("canvas");
  speed = 0.3;
  cell = 1;
  /** How many balls the bearing has; the red one is the last. */
  count = BALLS;
  private filled: number[] = Array(BALLS).fill(1);
  pointer = { x: 0, y: 0 };
  private gl: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private lens = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 20);
  private body = new THREE.Group();
  private outer = new THREE.Group();
  private inner = new THREE.Group();
  private balls = new THREE.Group();
  private line: THREE.Mesh;
  private steel = this.make(0.95, 0.06);
  private ring = this.make(0.5, 0.03, THREE.DoubleSide);
  private red = this.make(1.3, 0.42);
  private edge = new THREE.LineBasicMaterial();
  private pen = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });
  private time = 0;
  private turning = 0.3;
  private size = 0;

  constructor(theme: Theme) {
    this.canvas.style.cssText = "display:block;width:100%;height:100%;image-rendering:pixelated";
    this.gl = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: false, alpha: true, powerPreference: "low-power" });
    this.gl.outputColorSpace = THREE.LinearSRGBColorSpace;
    this.lens.position.z = 6;
    this.outer.add(...this.solid(OUTER));
    const mark = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.01, 0.045), this.edge);
    mark.position.set(0.7, H, 0);
    this.inner.add(...this.solid(INNER), mark);
    const ball = new THREE.SphereGeometry(BALL, 32, 24);
    for (let i = 0; i < BALLS; i++) this.balls.add(new THREE.Mesh(ball, i ? this.steel : this.red));
    this.line = new THREE.Mesh(new THREE.RingGeometry(1.436, 1.464, 160).rotateX(-Math.PI / 2), this.pen);
    this.line.visible = false;
    this.body.add(this.outer, this.inner, this.balls, this.line);
    this.body.rotation.set(POSE.x, 0, POSE.z);
    this.scene.add(this.body);
    this.paint(theme);
    this.build(BUILD);
  }

  private make(gain: number, floor: number, side: THREE.Side = THREE.FrontSide) {
    return new THREE.ShaderMaterial({
      vertexShader,
      fragmentShader,
      side,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
      uniforms: { uLight: { value: null }, uDark: { value: null }, uRim: { value: null }, uGain: { value: gain }, uFloor: { value: floor } },
    });
  }

  private solid(shape: [number, number][]) {
    const body = lathe(shape);
    body.computeVertexNormals();
    return [new THREE.Mesh(body, this.ring), new THREE.LineSegments(new THREE.EdgesGeometry(lathe(shape), 40), this.edge)];
  }

  paint(theme: Theme) {
    const p = PALETTE[theme];
    const set = (m: THREE.ShaderMaterial, light: string, rim: string) => {
      m.uniforms.uLight.value = raw(light);
      m.uniforms.uDark.value = raw(p.dark);
      m.uniforms.uRim.value = raw(rim);
    };
    set(this.steel, p.light, p.rim);
    set(this.ring, p.light, p.dark);
    set(this.red, p.red, p.red);
    this.edge.color.setRGB(...raw(p.rim).toArray(), THREE.LinearSRGBColorSpace);
    this.pen.color.setRGB(...raw(p.red).toArray(), THREE.LinearSRGBColorSpace);
  }

  /** Puts every part where it is `t` seconds after the pen closed its circle. */
  build(t: number) {
    const rise = soft(span(t, 0, 0.45));
    this.line.visible = t < 0.45;
    this.outer.scale.y = Math.max(0.001, rise);
    const inner = span(t, 0.3, 0.7);
    this.inner.visible = inner > 0;
    this.inner.position.y = 2.6 * (1 - drop(inner));
    this.balls.children.forEach((ball, i) => {
      // The red ball has the number 0 and comes last.
      const begin = i ? 0.6 + (i - 1) * 0.06 : 1.27;
      const p = span(t, begin, begin + 0.33);
      const angle = (i / BALLS) * Math.PI * 2 + 0.35 - (1 - soft(p)) * 1.1;
      ball.visible = p > 0;
      ball.position.set(Math.cos(angle) * PITCH, 1.5 * (1 - drop(p)), Math.sin(angle) * PITCH);
    });
    if (t < BUILD) {
      // The circle is seen from straight above; the bearing then leans into its pose.
      const lean = soft(span(t, 0, 1.2));
      this.body.rotation.x = Math.PI / 2 + (POSE.x - Math.PI / 2) * lean;
      this.body.rotation.z = POSE.z * lean;
      this.turning = 0;
    }
  }

  move() {
    const now = performance.now() / 1000;
    const passed = Math.min(now - this.time, 0.2);
    this.time = now;
    this.turning += (this.speed - this.turning) * Math.min(1, passed * 4);
    const turn = this.turning * passed;
    this.balls.rotation.y += turn;
    // The inner ring turns a little more than twice as fast as the balls.
    this.inner.rotation.y += turn * 2.4;
    this.fill(passed);
    const ease = Math.min(1, passed * 5);
    this.body.rotation.x += (POSE.x + this.pointer.y * 0.5 - this.body.rotation.x) * ease;
    this.body.rotation.z += (POSE.z - this.pointer.x * 0.5 - this.body.rotation.z) * ease;
  }

  /** Lets balls drop in or leave until `count` of them are there. */
  fill(passed: number) {
    this.balls.children.forEach((ball, i) => {
      const wanted = (i || BALLS) <= this.count ? 1 : 0;
      if (this.filled[i] === wanted) return;
      const p = (this.filled[i] = wanted ? Math.min(1, this.filled[i] + passed / 0.5) : 0);
      ball.visible = p > 0;
      ball.position.y = 1.5 * (1 - drop(p));
    });
  }

  /** Draws the bearing for a square of so many CSS pixels. */
  draw(width: number) {
    const dots = Math.max(1, Math.round((width * devicePixelRatio) / Math.max(1, Math.round(devicePixelRatio * this.cell))));
    if (dots !== this.size) {
      this.size = dots;
      this.gl.setSize(dots, dots, false);
      const half = 3.05 / 2;
      Object.assign(this.lens, { left: -half, right: half, top: half, bottom: -half });
      this.lens.updateProjectionMatrix();
    }
    this.gl.render(this.scene, this.lens);
  }
}
