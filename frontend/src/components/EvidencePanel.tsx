import type { DiagnoseResponse, ForumEvidence, ManualEvidence } from "../api/types";
import Icon from "./Icon";

function ManualCard({ e }: { e: ManualEvidence }) {
  return (
    <div className="page" id={e.id}>
      {e.matched_by && e.matched_by !== "text" && <span className="pill img"><Icon name="image" size={13} /> matched by image</span>}{" "}
      <b>{e.section}</b> <span className="muted">(p.{e.page} · {e.manual_name})</span>
      {e.table ? (
        <table>
          <thead>
            <tr>{e.table.rows[0].map((h) => <th key={h}>{h}</th>)}</tr>
          </thead>
          <tbody>
            {e.table.rows.slice(1).map((row, i) => (
              // rows[0] is the header, so body row i is table row i+1
              <tr key={i} className={i + 1 === e.table!.highlight_row ? "hit" : ""}>
                {row.map((c, j) => <td key={j}>{c}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        e.text && <p>{e.text}</p>
      )}
      {e.page_image_url && (
        <a className={"page-thumb" + (e.matched_by === "image" ? " big" : "")} href={e.page_image_url} target="_blank" rel="noopener noreferrer" title="Open the full manual page">
          <img src={e.page_image_url} alt={`Manual page ${e.page}`} loading="lazy" />
          <span>Open page {e.page} <Icon name="external" size={12} /></span>
        </a>
      )}
    </div>
  );
}

const SOURCE: Record<ForumEvidence["source"], { name: string; action: string }> = {
  reddit: { name: "Reddit", action: "Open on Reddit" },
  youtube: { name: "YouTube", action: "Watch on YouTube" },
  ifixit: { name: "iFixit", action: "Open on iFixit" },
  forum: { name: "Forum", action: "Open post" },
};

function CaseCard({ f }: { f: ForumEvidence }) {
  const s = SOURCE[f.source] ?? SOURCE.forum;
  return (
    <div className={"case " + f.source} id={f.id}>
      <div className="case-head">
        <span className="pill forum">{s.name}</span>
        {f.source !== "youtube" && <span className="meta">{f.resolved ? "Solved" : "Unsolved"}{f.score ? ` · ${f.score} upvotes` : ""}</span>}
      </div>
      {f.title && <b className="case-title">{f.title}</b>}
      <q>{f.excerpt}</q>
      {f.url && <a className="link" href={f.url} target="_blank" rel="noopener noreferrer">{s.action} <Icon name="external" size={12} /></a>}
    </div>
  );
}

export default function EvidencePanel({ result }: { result: DiagnoseResponse }) {
  if (result.manual_evidence.length === 0 && result.forum_evidence.length === 0) return null;
  return (
    <section className="card two">
      <div>
        <h2>Sources · official manual</h2>
        {result.manual_evidence.length === 0
          ? <div className="meta">Nothing found in your manuals for this problem.</div>
          : result.manual_evidence.map((e) => <ManualCard key={e.id} e={e} />)}
      </div>
      <div>
        <h2>Sources · community fixes &amp; videos</h2>
        {result.forum_evidence.length === 0
          ? <div className="meta">No similar community cases yet.</div>
          : result.forum_evidence.map((f) => <CaseCard key={f.id} f={f} />)}
      </div>
    </section>
  );
}
