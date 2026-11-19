import type { Manual } from "../api/types";

interface Props {
  manuals: Manual[];
  selected: string[];
  onChange: (ids: string[]) => void;
}

export default function ManualList({ manuals, selected, onChange }: Props) {
  const toggle = (id: string) =>
    onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  return (
    <section className="card">
      <h2>1 · Your manuals</h2>
      <div className="manuals">
        {manuals.map((m) => (
          <button key={m.id} type="button" className={"manual" + (selected.includes(m.id) ? " on" : "")}
                  aria-pressed={selected.includes(m.id)} onClick={() => toggle(m.id)}>
            <div className="pdf">PDF</div>
            <div><b>{m.name}</b><small>{m.pages} pages · indexed</small></div>
          </button>
        ))}
      </div>
      {/* TODO (team task): real upload -> POST /manuals, then refresh the list */}
      <div className="drop">+ Upload a PDF manual (coming soon)</div>
    </section>
  );
}
