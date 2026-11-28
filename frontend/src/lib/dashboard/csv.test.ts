import { describe, expect, it } from "vitest";

import { BOM, neutralise, toCsv } from "@/lib/dashboard/csv";

/** A small RFC 4180 reader, enough to round-trip what toCsv writes. */
function parse(text: string): string[][] {
  const body = text.startsWith(BOM) ? text.slice(1) : text;
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < body.length; i += 1) {
    const char = body[i]!;
    if (quoted) {
      if (char === '"' && body[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (char === '"') quoted = false;
      else cell += char;
    } else if (char === '"') quoted = true;
    else if (char === ",") {
      row.push(cell);
      cell = "";
    } else if (char === "\r" && body[i + 1] === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
      i += 1;
    } else cell += char;
  }
  return rows;
}

describe("csv (requirements 6.7, 6.10)", () => {
  it("neutralises cells that a spreadsheet would run as a formula", () => {
    for (const start of ["=", "+", "-", "@"]) {
      expect(neutralise(`${start}SUM(A1)`)).toBe(`'${start}SUM(A1)`);
    }
    expect(neutralise("Backend Engineer")).toBe("Backend Engineer");
    expect(neutralise("12")).toBe("12");
  });

  it("quotes commas, quotes and line breaks", () => {
    const text = toCsv([["a,b", 'say "hi"', "two\nlines", "plain"]]);
    expect(text).toBe(`${BOM}"a,b","say ""hi""","two\nlines",plain\r\n`);
  });

  it("starts with a UTF-8 byte-order mark", () => {
    expect(toCsv([["x"]]).startsWith(BOM)).toBe(true);
  });

  it("round-trips the rendered rows, Arabic and Hebrew included", () => {
    const rows = [
      ["الشهر", "חודש", "Placed"],
      ["2026-09", "x", "3"],
      ["مهندس, برمجيات", 'מהנדס "תוכנה"', "0"],
    ];
    expect(parse(toCsv(rows))).toEqual(rows);
  });

  it("round-trips a neutralised cell with its prefix", () => {
    expect(parse(toCsv([["=1+1"]]))).toEqual([["'=1+1"]]);
  });
});
