import { Fragment, type ReactNode } from "react";

// Render a bounded Markdown subset as React nodes. HTML is always plain text;
// links allow only HTTP(S), local paths and anchors. No HTML injection or images.
function highlightSegment(text: string, query?: string): ReactNode {
  const q = query?.trim();
  if (!q || q.length < 2) return text;
  const lower = text.toLowerCase();
  const needle = q.toLowerCase();
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let idx = lower.indexOf(needle, cursor);
  let k = 0;
  while (idx >= 0) {
    if (idx > cursor) nodes.push(text.slice(cursor, idx));
    nodes.push(
      <mark key={`m-${k++}`} className="assistant-search-mark">
        {text.slice(idx, idx + q.length)}
      </mark>,
    );
    cursor = idx + q.length;
    idx = lower.indexOf(needle, cursor);
  }
  if (nodes.length === 0) return text;
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

function inline(text: string, highlightQuery?: string): ReactNode[] {
  const pattern = /(`[^`\n]+`|\*\*[^*]+\*\*|__[^_]+__|\[[^\]\n]+\]\([^\s)]+\)|\*[^*\n]+\*)/g;
  const parts: ReactNode[] = []; let start = 0;
  for (const match of text.matchAll(pattern)) {
    parts.push(highlightSegment(text.slice(start, match.index), highlightQuery)); const token = match[0];
    if (token.startsWith("`")) parts.push(<code key={match.index}>{token.slice(1,-1)}</code>);
    else if (token.startsWith("**") || token.startsWith("__")) parts.push(<strong key={match.index}>{inline(token.slice(2,-2), highlightQuery)}</strong>);
    else if (token.startsWith("*")) parts.push(<em key={match.index}>{inline(token.slice(1,-1), highlightQuery)}</em>);
    else {
      const link = token.match(/^\[([^\]]+)\]\((.+)\)$/)!;
      const href = link[2];
      parts.push(/^(https?:\/\/|\/(?!\/)|#)/i.test(href) && !/[\u0000-\u0020\\]/.test(href)
        ? <a key={match.index} href={href} target={href.startsWith("http") ? "_blank" : undefined} rel="noopener noreferrer">{inline(link[1], highlightQuery)}</a>
        : <Fragment key={match.index}>{link[1]}</Fragment>);
    }
    start = match.index! + token.length;
  }
  parts.push(highlightSegment(text.slice(start), highlightQuery)); return parts;
}
function splitPipeRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map(cell => cell.trim());
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes("|") && !trimmed.includes("-")) return false;
  const cells = splitPipeRow(trimmed);
  return cells.length > 0 && cells.every(c => /^:?-{2,}:?$/.test(c));
}

function tableAlignments(sepLine: string): Array<"left" | "center" | "right" | undefined> {
  return splitPipeRow(sepLine).map(c =>
    c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : c.startsWith(":") ? "left" : undefined
  );
}

export default function AssistantMarkdown({ text, highlightQuery }: { text: string; highlightQuery?: string }) {
  const lines = text.replaceAll("\r\n", "\n").split("\n"), nodes: ReactNode[] = [];
  for (let i = 0; i < lines.length;) {
    const line = lines[i], key = i;
    if (!line.trim()) { i++; continue; }
    if (line.startsWith("```")) {
      const code: string[] = []; i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      if (i < lines.length) i++;
      nodes.push(<pre key={key}><code>{code.join("\n")}</code></pre>); continue;
    }
    if (/^#{1,6}\s/.test(line)) { nodes.push(<h3 key={key}>{inline(line.replace(/^#{1,6}\s+/, ""), highlightQuery)}</h3>); i++; continue; }
    if (line.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitPipeRow(line);
      const aligns = tableAlignments(lines[i + 1]);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        rows.push(splitPipeRow(lines[i++]));
      }
      nodes.push(
        <div key={key} className="assistant-table-wrap">
          <table>
            <thead>
              <tr>
                {headers.map((h, idx) => (
                  <th key={idx} style={aligns[idx] ? { textAlign: aligns[idx] } : undefined}>{inline(h, highlightQuery)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, rIdx) => (
                <tr key={rIdx}>
                  {headers.map((_, cIdx) => (
                    <td key={cIdx} style={aligns[cIdx] ? { textAlign: aligns[cIdx] } : undefined}>{inline(r[cIdx] ?? "", highlightQuery)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }
    if (/^\s*([-*+] |\d+\. )/.test(line)) {
      const ordered = /^\s*\d+\./.test(line), items: ReactNode[] = [];
      while (i < lines.length && (ordered ? /^\s*\d+\. / : /^\s*[-*+] /).test(lines[i])) {
        items.push(<li key={i}>{inline(lines[i++].replace(/^\s*(?:[-*+]|\d+\.)\s+/, ""), highlightQuery)}</li>);
      }
      nodes.push(ordered ? <ol key={key}>{items}</ol> : <ul key={key}>{items}</ul>); continue;
    }
    if (line.startsWith("> ")) { nodes.push(<blockquote key={key}>{inline(line.slice(2), highlightQuery)}</blockquote>); i++; continue; }
    const paragraph = [line]; i++;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,6}\s|```|> |\s*[-*+] |\s*\d+\. )/.test(lines[i]) &&
      !(lines[i].includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
    ) paragraph.push(lines[i++]);
    nodes.push(<p key={key}>{inline(paragraph.join("\n"), highlightQuery)}</p>);
  }
  return <div className="assistant-markdown">{nodes}</div>;
}
