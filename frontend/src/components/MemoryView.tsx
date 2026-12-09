import { useEffect, useState } from "react";
import { deleteAppliance, listAppliances, saveAppliance } from "../api/client";
import type { Appliance, Category } from "../api/types";
import Icon, { categoryIcon } from "./Icon";

const EMPTY = { category: "", brand: "", model: "", nickname: "", notes: "" };

/** Memory: the user's appliances. Learned from answers or added by hand; sent to the assistant as context. */
export default function MemoryView({ categories, onChange }: { categories: Category[]; onChange: () => void }) {
  const [apps, setApps] = useState<Appliance[] | null>(null);
  const [form, setForm] = useState<typeof EMPTY & { id?: string }>(EMPTY);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => listAppliances().then(setApps).catch((e) => setError(String(e.message ?? e)));
  useEffect(() => { load(); }, []);
  const cat = (id: string) => categories.find((c) => c.id === id);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try { await saveAppliance(form); setForm(EMPTY); setOpen(false); await load(); onChange(); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
  }

  return (
    <section className="card wide">
      <div className="view-head">
        <h2>My appliances (memory)</h2>
        {!open && <button className="btn small" onClick={() => { setForm(EMPTY); setOpen(true); }}><Icon name="plus" size={14} /> Add appliance</button>}
      </div>
      <p className="meta">HomeFix remembers your appliances so you don't have to repeat the brand and model.
        When you pick a category, it tells the assistant which one you own. Appliances are also learned automatically from answers.</p>
      {error && <div className="form-error">{error}</div>}

      {open && (
        <form className="upload mem-form" onSubmit={submit}>
          <div className="row2">
            <div>
              <label htmlFor="m-cat">Category</label>
              <select id="m-cat" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} required>
                <option value="">Choose…</option>
                {categories.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="m-nick">Nickname <span className="muted">(optional)</span></label>
              <input id="m-nick" className="input" value={form.nickname} onChange={(e) => setForm({ ...form, nickname: e.target.value })} placeholder="e.g. kitchen, basement" />
            </div>
          </div>
          <div className="row2">
            <div>
              <label htmlFor="m-brand">Brand</label>
              <input id="m-brand" className="input" value={form.brand} onChange={(e) => setForm({ ...form, brand: e.target.value })} placeholder="e.g. Bosch" />
            </div>
            <div>
              <label htmlFor="m-model">Model <span className="muted">(on the label inside the door)</span></label>
              <input id="m-model" className="input" value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} placeholder="e.g. SHX9PCL5N" />
            </div>
          </div>
          <label htmlFor="m-notes">Notes <span className="muted">(optional)</span></label>
          <input id="m-notes" className="input" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="e.g. bought 2019, filter replaced in March" maxLength={200} />
          <div className="row-btns">
            <button className="btn" type="submit" disabled={!form.category}>{form.id ? "Save changes" : "Remember this appliance"}</button>
            <button className="btn ghost" type="button" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </form>
      )}

      {apps === null ? <div className="meta">Loading…</div> :
       apps.length === 0 ? <div className="empty">Nothing remembered yet.</div> : (
        <ul className="history">
          {apps.map((a) => (
            <li key={a.id}>
              <span className="list-icon"><Icon name={categoryIcon(a.category)} size={22} /></span>
              <div className="h-main">
                <div className="meta">{cat(a.category)?.label ?? a.category}{a.nickname ? ` · ${a.nickname}` : ""}{a.learned ? " · learned from a diagnosis" : ""}</div>
                <b>{[a.brand, a.model].filter(Boolean).join(" ") || "Unknown model"}</b>
                {a.notes && <div className="h-diag">{a.notes}</div>}
              </div>
              <div className="h-actions">
                <button className="btn ghost small" onClick={() => { setForm({ id: a.id, category: a.category, brand: a.brand, model: a.model, nickname: a.nickname, notes: a.notes }); setOpen(true); }}>Edit</button>
                <button className="link danger" onClick={async () => { await deleteAppliance(a.id); await load(); onChange(); }}>Forget</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
