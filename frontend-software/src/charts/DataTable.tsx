import { plain } from "./shared";

const text = (value: unknown) => (typeof value === "number" ? plain(value) : value == null ? "unknown" : String(value));
const figure = (value: unknown) => typeof value === "number" || (typeof value === "string" && /^[-+]?[₹$€£¥]?\s?[\d.,]+\s?%?( [a-z]+)?$/.test(value));

interface Props {
  rows: Record<string, unknown>[];
  label: string;
  /** Names the row of the user's own company. */
  own?: string;
}

/** Rows as the backend wrote them; the keys of the first row are the headings. */
export function DataTable({ rows, label, own }: Props) {
  const heads = Object.keys(rows[0] ?? {});
  const right = new Set(heads.filter((h) => rows.some((r) => figure(r[h])) && rows.every((r) => r[h] == null || figure(r[h]) || r[h] === "none")));
  return (
    <div className="max-h-[440px] overflow-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="figures w-full text-left" style={{ minWidth: heads.length * 104 }}>
        <thead className="sticky top-0 bg-surface text-muted">
          <tr>
            {heads.map((h) => (
              <th key={h} scope="col" className={`border-b py-2 pr-5 align-bottom first-letter:uppercase last:pr-0 ${right.has(h) ? "text-right" : ""}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b last:border-0">
              {heads.map((h) => (
                <td key={h} className={`py-2 pr-5 align-top last:pr-0 ${right.has(h) ? "text-right whitespace-nowrap" : ""} ${own && row[heads[0]] === own ? "text-red" : ""}`}>
                  {text(row[h])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
