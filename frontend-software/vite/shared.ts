import { readFileSync } from "node:fs";
import type { Plugin } from "vite";

/** Asks for the two main fonts together with the script, so the text does not move when they arrive. */
export const fontsFirst: Plugin = {
  name: "fonts-first",
  transformIndexHtml: {
    order: "post",
    handler: (_html, { bundle }) =>
      Object.keys(bundle ?? {})
        .filter((name) => /(butterfly-kids|scope-one)-latin-400.*\.woff2$/.test(name))
        .map((name) => ({ tag: "link", attrs: { rel: "preload", as: "font", type: "font/woff2", href: `/${name}`, crossorigin: "" }, injectTo: "head" as const })),
  },
};

const FILES = { "theme.js": "text/javascript", "mark.svg": "image/svg+xml" };
const read = (name: string) => readFileSync(new URL(`../public/${name}`, import.meta.url));

/** Gives the website the public files that belong to the software. */
export const sharedFiles: Plugin = {
  name: "shared-files",
  configureServer(server) {
    for (const [name, type] of Object.entries(FILES))
      server.middlewares.use(`/${name}`, (_request, reply) => {
        reply.setHeader("Content-Type", type);
        reply.end(read(name));
      });
  },
  generateBundle() {
    for (const name of Object.keys(FILES)) this.emitFile({ type: "asset", fileName: name, source: read(name) });
  },
};
