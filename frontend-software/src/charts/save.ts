import font from "@fontsource/scope-one/files/scope-one-latin-400-normal.woff2?url";
import extra from "@fontsource/scope-one/files/scope-one-latin-ext-400-normal.woff2?url";
import { saveBlob } from "@/api/client";

const NS = "http://www.w3.org/2000/svg";
const PAD = 28;

async function fontFace(url: string, range: string) {
  const bytes = new Uint8Array(await (await fetch(url)).arrayBuffer());
  const text = btoa(bytes.reduce((s, b) => s + String.fromCharCode(b), ""));
  return `@font-face{font-family:"Scope One";src:url(data:font/woff2;base64,${text});unicode-range:${range}}`;
}

function text(words: string, x: number, y: number, size: number, fill: string) {
  const t = document.createElementNS(NS, "text");
  for (const [k, v] of Object.entries({ x, y, "font-size": size, fill })) t.setAttribute(k, String(v));
  t.textContent = words;
  return t;
}

/** The drawing with title, key and colours of its own, so that it can stand alone. */
async function standalone(figure: HTMLElement, title: string, synthetic: boolean) {
  const source = figure.querySelector<SVGSVGElement>("svg[data-chart], .vega-embed svg");
  if (!source) throw new Error("There is no drawing to save");
  const { width, height } = source.getBoundingClientRect();
  const style = getComputedStyle(document.documentElement);
  const colour = (name: string) => style.getPropertyValue(name).trim();
  const wide = Math.ceil(width + PAD * 2);
  const out = document.createElementNS(NS, "svg");
  const back = document.createElementNS(NS, "rect");
  for (const [k, v] of Object.entries({ width: "100%", height: "100%", fill: colour("--surface") })) back.setAttribute(k, v);
  out.append(back, text(title, PAD, PAD + 16, 20, colour("--ink")));
  let y = PAD + 34;
  if (synthetic) out.append(text("Synthetic data", PAD, (y += 14), 14, colour("--ink")));

  const pen = document.createElement("canvas").getContext("2d")!;
  pen.font = '14px "Scope One"';
  let x = PAD;
  y += 12;
  for (const item of figure.querySelectorAll("figcaption li")) {
    const words = item.lastChild?.textContent ?? "";
    const room = 26 + pen.measureText(words).width + 20;
    if (x + room > wide - PAD && x > PAD) [x, y] = [PAD, y + 24];
    const mark = item.querySelector("svg")!.cloneNode(true) as SVGSVGElement;
    for (const [k, v] of Object.entries({ x, y, width: 18, height: 18 })) mark.setAttribute(k, String(v));
    out.append(mark, text(words, x + 24, y + 14, 14, colour("--muted")));
    x += room;
  }
  y += 40;
  const drawing = source.cloneNode(true) as SVGSVGElement;
  for (const [k, v] of Object.entries({ x: PAD, y, width, height, overflow: "visible" })) drawing.setAttribute(k, String(v));
  drawing.removeAttribute("class");
  out.append(drawing);
  // Entrance motions would leave strokes unfinished in a file.
  for (const el of out.querySelectorAll("[class]")) el.removeAttribute("class");
  for (const el of out.querySelectorAll("[style]")) el.removeAttribute("style");

  const total = Math.ceil(y + height + PAD);
  for (const [k, v] of Object.entries({ xmlns: NS, width: wide, height: total, viewBox: `0 0 ${wide} ${total}`, "font-family": '"Scope One", serif' })) out.setAttribute(k, String(v));
  const faces = document.createElementNS(NS, "style");
  faces.textContent = (await Promise.all([fontFace(font, "U+0000-00FF,U+2000-206F,U+2212"), fontFace(extra, "U+0100-02FF,U+20A0-20C0")])).join("");
  out.prepend(faces);
  const markup = new XMLSerializer().serializeToString(out).replace(/var\((--[a-z-]+)\)/g, (_, name) => colour(name).replaceAll('"', "'"));
  return { markup, width: wide, height: total };
}

export async function saveChart(figure: HTMLElement, title: string, synthetic: boolean, kind: "svg" | "png") {
  const { markup, width, height } = await standalone(figure, title, synthetic);
  const svg = new Blob([markup], { type: "image/svg+xml" });
  const name = `${title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}.${kind}`;
  if (kind === "svg") return saveBlob(svg, name);
  const image = new Image();
  image.src = URL.createObjectURL(svg);
  await image.decode();
  const canvas = Object.assign(document.createElement("canvas"), { width: width * 2, height: height * 2 });
  canvas.getContext("2d")!.drawImage(image, 0, 0, width * 2, height * 2);
  URL.revokeObjectURL(image.src);
  const png = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/png"));
  if (!png) throw new Error("The picture could not be made");
  saveBlob(png, name);
}
