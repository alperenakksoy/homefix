import { useState } from "react";
import type { Category, Manual } from "../api/types";
import UploadForm from "./UploadForm";

interface Props {
  category: Category | null;
  manuals: Manual[];          // already filtered to the chosen category
  onUploaded: (m: Manual) => void;
}

/** The manuals HomeFix will search for the chosen category, plus "add a manual". */
export default function ManualList({ category, manuals, onUploaded }: Props) {
  const [adding, setAdding] = useState(false);
  if (!category) return null;

  return (
    <section className="card">
      <h2>{category.icon} {category.label} manuals</h2>
      {manuals.length === 0 ? (
        <div className="meta">No manuals for this category yet. Add one so HomeFix can give official instructions;
          until then answers come from community fixes only.</div>
      ) : (
        <div className="manuals">
          {manuals.map((m) => (
            <div key={m.id} className="manual">
              <div className="pdf">PDF</div>
              <div><b>{m.name}</b><small>{m.pages} pages · ready</small></div>
            </div>
          ))}
        </div>
      )}
      {adding ? (
        <UploadForm category={category.id} onCancel={() => setAdding(false)}
                    onDone={(m) => { setAdding(false); onUploaded(m); }} />
      ) : (
        <button type="button" className="drop" onClick={() => setAdding(true)}>+ Add a manual for {category.label.toLowerCase()}</button>
      )}
    </section>
  );
}
