import type { ReportBlock } from "@/api/events";

export interface Sentence {
  text: string;
  claims: string[];
}
export interface ClaimFigure {
  slot: string;
  value: string;
  record_id: string;
  path: string;
}
export interface Claim {
  claim: string;
  text: string;
  type: string;
  certainty: "high" | "medium" | "low";
  quotes: string[];
  references: string[];
  figures: ClaimFigure[];
}
export interface MetricRow {
  label: string;
  value: string;
  low?: string;
  high?: string;
  raw?: string;
}
export interface Section {
  id: string;
  blocks: ReportBlock[];
  notes: ReportBlock[];
  missing?: ReportBlock;
}

export const PLAIN_NOTE = "Please note";
export const isLabel = (b: ReportBlock) => b.content.role === "label";
export const sentencesOf = (b: ReportBlock): Sentence[] =>
  Array.isArray(b.content.sentences) && b.content.sentences.length ? (b.content.sentences as Sentence[]) : [{ text: String(b.content.text ?? ""), claims: [] }];
export const claimsOf = (blocks: ReportBlock[]): Claim[] => blocks.flatMap((b) => (b.block_type === "evidence" ? (b.content.claims as Claim[]) : []));
export const claimMap = (blocks: ReportBlock[]): Record<string, Claim> => Object.fromEntries(claimsOf(blocks).map((c) => [c.claim, c]));

/** Sections in the order of the backend; notes and gaps in the data are kept apart. */
export function sectionsOf(blocks: ReportBlock[], depth: "brief" | "full"): Section[] {
  const out: Section[] = [];
  for (const b of [...blocks].sort((x, y) => x.order - y.order)) {
    if (isLabel(b) || (depth === "brief" && b.depth !== "brief") || b.block_type === "question" || b.block_type === "approval") continue;
    let section = out.find((s) => s.id === b.section);
    if (!section) out.push((section = { id: b.section, blocks: [], notes: [] }));
    if (b.block_type === "caveat" && b.content.missing) section.missing = b;
    else if (b.block_type === "caveat") section.notes.push(b);
    else section.blocks.push(b);
  }
  // Notes with a name of their own, such as the parts without a model, come first.
  for (const s of out) s.notes.sort((a, b) => Number(a.title === PLAIN_NOTE) - Number(b.title === PLAIN_NOTE));
  return out;
}

/** Where a claim is first said, so that the pen can circle it. */
export function placeOf(blocks: ReportBlock[], claim: string): { id: string; depth: "brief" | "full" } | null {
  for (const b of [...blocks].sort((x, y) => x.order - y.order)) {
    if (b.block_type !== "text" && b.block_type !== "caveat") continue;
    const at = sentencesOf(b).findIndex((s) => s.claims.includes(claim));
    if (at >= 0) return { id: `${b.id}:${at}`, depth: b.depth };
  }
  return null;
}

/** The upload that would fill an empty section. */
export const FILLS: Record<string, string> = {
  position: "The needed figures of the company, and a panel with figures of other firms",
  peers: "A panel with figures of other firms, or a peer list",
  gaps: "The needed figures of the company, and a panel with figures of other firms",
  technology: "Annual reports, datasheets or presentations of the peers",
  market: "A dated news item, a market report, trade data or a price series",
  potential: "The needed figures of the company, and a panel with figures of other firms",
  confidence: "A panel with figures of more firms",
};
