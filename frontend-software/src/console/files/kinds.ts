/** File kinds with the words shown for them. */
export const FILE_KINDS: Record<string, { label: string; firm?: boolean; own?: boolean }> = {
  company_statement: { label: "Financial statement of this company", own: true },
  product_lines: { label: "Product lines of this company", own: true },
  panel_template: { label: "Panel of peer figures (template)" },
  prowess: { label: "Prowess export" },
  capitaline: { label: "Capitaline export" },
  annual_report: { label: "Annual report", firm: true },
  investor_presentation: { label: "Investor presentation", firm: true },
  datasheet: { label: "Datasheet", firm: true },
  company_page: { label: "Company page", firm: true },
  papers: { label: "Research papers" },
  news: { label: "News" },
  market_report: { label: "Market report" },
  trade_data: { label: "Trade data" },
  price_series: { label: "Price series" },
  peer_list: { label: "List of peers" },
  golden_figures: { label: "Checked figures for tests" },
  golden_peers: { label: "Checked peers for tests" },
};
export const kindLabel = (kind: string) => FILE_KINDS[kind]?.label ?? kind;
export const FILE_STATUS: Record<string, string> = {
  stored: "Stored, a run will read it",
  ok: "Read",
  partial: "Read with problems",
  failed: "Could not be read",
};
