import { useState } from "react";
import type { Category, Manual } from "../api/types";
import UploadForm from "./UploadForm";
import Icon, { categoryIcon } from "./Icon";

interface Props {
  categories: Category[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  onCreated: (m: Manual) => void;   // a new category was created with its first manual
}

const OTHERS = "__others__";

/** Step 1: big tiles for the common appliances, plus "Others" for user-created categories. */
export default function CategoryPicker({ categories, selected, onSelect, onCreated }: Props) {
  const builtin = categories.filter((c) => c.builtin);
  const custom = categories.filter((c) => !c.builtin);
  const [othersOpen, setOthersOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const customSelected = custom.some((c) => c.id === selected);
  const showOthers = othersOpen || customSelected;

  return (
    <section className="card">
      <h2><span className="step-n">1</span>What needs fixing?</h2>
      <div className="tiles" role="radiogroup" aria-label="Appliance category">
        {builtin.map((c) => (
          <button key={c.id} type="button" role="radio" aria-checked={selected === c.id}
                  className={"tile" + (selected === c.id ? " on" : "")}
                  onClick={() => { onSelect(selected === c.id ? null : c.id); setOthersOpen(false); setCreating(false); }}>
            <span className="tile-icon"><Icon name={categoryIcon(c.id)} size={28} /></span>
            <span>{c.label}</span>
            <small>{c.manuals ? `${c.manuals} manual${c.manuals > 1 ? "s" : ""}` : "no manuals yet"}</small>
          </button>
        ))}
        <button type="button" role="radio" aria-checked={showOthers} key={OTHERS}
                className={"tile" + (showOthers ? " on" : "")}
                onClick={() => { setOthersOpen(!showOthers); if (showOthers) onSelect(null); }}>
          <span className="tile-icon"><Icon name="plus" size={28} /></span>
          <span>Others</span>
          <small>{custom.length ? `${custom.length} custom` : "add your own"}</small>
        </button>
      </div>

      {showOthers && (
        <div className="others">
          {custom.length > 0 && (
            <>
              <div className="meta">Your categories</div>
              <div className="chips">
                {custom.map((c) => (
                  <button key={c.id} type="button" className={"chip" + (selected === c.id ? " on" : "")}
                          onClick={() => { onSelect(c.id); setCreating(false); }}>
                    <Icon name="wrench" size={14} /> {c.label} <span className="muted">· {c.manuals}</span>
                  </button>
                ))}
              </div>
            </>
          )}
          {creating ? (
            <UploadForm createCategory onCancel={() => setCreating(false)}
                        onDone={(m) => { setCreating(false); onCreated(m); }} />
          ) : (
            <button type="button" className="link" onClick={() => setCreating(true)}>
              <Icon name="plus" size={14} /> Create a category from your own manual
            </button>
          )}
        </div>
      )}
    </section>
  );
}
