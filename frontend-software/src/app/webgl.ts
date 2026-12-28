let known: boolean | undefined;

export function hasWebgl() {
  if (known !== undefined) return known;
  try {
    const context = document.createElement("canvas").getContext("webgl2");
    context?.getExtension("WEBGL_lose_context")?.loseContext();
    known = !!context;
  } catch {
    known = false;
  }
  return known;
}
