import type { DiagnoseResponse } from "../api/types";

/** "manual:p31" -> "Manual p.31" ; "forum:r1" -> "Forum #r1" */
function citeLabel(id: string): { label: string; forum: boolean } {
  const [kind, rest] = id.split(":");
  return kind === "manual"
    ? { label: `Manual ${rest.replace(/^p/, "p.")}`, forum: false }
    : { label: `Forum #${rest}`, forum: true };
}

export default function DiagnosisCard({ result }: { result: DiagnoseResponse }) {
  const { extracted: x } = result;
  return (
    <section className="card">
      <h2>Diagnosis</h2>
      <div className="summary">
        <h3>{result.diagnosis}</h3>
        <span className="pill ok">Confidence {Math.round(result.confidence * 100)}%</span>
        <span className="pill forum">{result.forum_evidence.length} similar cases</span>
      </div>
      <div className="meta">
        Read from photo: <b>{x.error_code ?? "?"}</b> · {x.brand ?? "?"} · {x.appliance_type ?? "?"}
      </div>
      <ol className="fix">
        {result.steps.map((s, i) => (
          <li key={i}>
            {s.text}{" "}
            {s.citations.map((c) => {
              const { label, forum } = citeLabel(c);
              return <span key={c} className={"cite" + (forum ? " f" : "")}>{label}</span>;
            })}
          </li>
        ))}
      </ol>
      {result.safety_note && <div className="safety">⚠ Safety: {result.safety_note}</div>}
    </section>
  );
}
