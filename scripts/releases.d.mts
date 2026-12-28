export interface Release {
  version: string;
  date: string | null;
  summary: string;
  added: string[];
  changed: string[];
  fixed: string[];
}
export function parse(text: string): Release[];
