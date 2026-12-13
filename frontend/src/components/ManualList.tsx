import { useState } from "react";
import type { Category, Manual } from "../api/types";
import UploadForm from "./UploadForm";
import Icon, { categoryIcon } from "./Icon";

interface Props {
  category: Category | null;
  manuals: Manual[];          // already filtered to the chosen category
  onUploaded: (m: Manual) => void;
}

/** The manuals HomeFix will search for the chosen category, plus "add a manual". */
export default function ManualList({ category, manuals, onUploaded }: Props) {
  const [adding, setAdding] = useState(false);
  const [all, setAll] = useState(false);              // long lists: first 3, then "Show all"
  if (!category) return null;

  return (
    <section className="card">
      <h2><Icon name={categoryIcon(category.id)} size={18} /> {category.label} manuals</h2>
      {manuals.length === 0 ? (
        <div className="meta">No manuals for this category yet. Add one so HomeFix can give official instructions;
          until then answers come from community fixes only.</div>
      ) : (
        <div className="manuals">
          {(all ? manuals : manuals.slice(0, 3)).map((m) => (
            <div key={m.id} className="manual">
              <div className="pdf"><Icon name="doc" size={18} /></div>
              <div><b>{m.name}</b><small>{m.pages} pages · ready</small></div>
            </div>
          ))}
        </div>
      )}
      {manuals.length > 3 && (
        <button type="button" className="link show-all" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${manuals.length} manuals`}
        </button>
      )}
      {adding ? (
        <UploadForm category={category.id} onCancel={() => setAdding(false)}
                    onDone={(m) => { setAdding(false); onUploaded(m); }} />
      ) : (
        <button type="button" className="drop" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> Add a manual for {category.label.toLowerCase()}</button>
      )}
    </section>
  );
}
