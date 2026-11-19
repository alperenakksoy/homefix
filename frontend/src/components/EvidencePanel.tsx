import type { DiagnoseResponse, ManualEvidence } from "../api/types";

function ManualCard({ e }: { e: ManualEvidence }) {
  return (
    <div className="page">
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
        <p>{e.text}</p>
      )}
    </div>
  );
}

export default function EvidencePanel({ result }: { result: DiagnoseResponse }) {
  return (
    <section className="card two">
      <div>
        <h2>Evidence · official manual</h2>
        {result.manual_evidence.map((e) => <ManualCard key={e.id} e={e} />)}
      </div>
      <div>
        <h2>Evidence · community cases</h2>
        {result.forum_evidence.map((f) => (
          <div className="case" key={f.id}>
            <span className="pill forum">{f.source} · {f.resolved ? "resolved" : "open"} · ▲{f.score}</span>
            <q>{f.excerpt}</q>
            <div className="meta">Similarity {f.similarity.toFixed(2)}</div>
            <div className="meter"><i style={{ width: `${f.similarity * 100}%` }} /></div>
          </div>
        ))}
      </div>
    </section>
  );
}
