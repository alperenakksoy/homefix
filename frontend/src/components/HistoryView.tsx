import { useEffect, useState } from "react";
import { deleteHistory, getHistory, listHistory } from "../api/client";
import type { Category, HistoryEntry, HistoryItem } from "../api/types";

interface Props {
  categories: Category[];
  onOpen: (h: HistoryEntry) => void;       // show the saved answer again
  onFollowUp: (h: HistoryEntry) => void;   // ask a follow-up on this case
}

function when(ts: number): string {
  const d = new Date(ts * 1000);
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return days === 0 ? `Today ${time}` : days === 1 ? `Yesterday ${time}` : d.toLocaleDateString();
}

/** Past diagnoses for this browser. */
export default function HistoryView({ categories, onOpen, onFollowUp }: Props) {
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  const load = () => listHistory().then(setItems).catch((e) => setError(String(e.message ?? e)));
  useEffect(() => { load(); }, []);

  const icon = (c?: string | null) => categories.find((x) => x.id === c)?.icon ?? "🔧";
  const shown = (items ?? []).filter((h) => !filter || (h.question + " " + h.diagnosis).toLowerCase().includes(filter.toLowerCase()));

  async function open(id: string, follow: boolean) {
    try { const h = await getHistory(id); (follow ? onFollowUp : onOpen)(h); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }

  return (
    <section className="card wide">
      <div className="view-head">
        <h2>History</h2>
        {items && items.length > 0 && (
          <>
            <input className="input search" placeholder="Search your history…" value={filter} onChange={(e) => setFilter(e.target.value)} />
            <button className="btn ghost small" onClick={async () => {
              if (confirm("Delete your whole history? This can't be undone.")) { await deleteHistory(); load(); }
            }}>Clear all</button>
          </>
        )}
      </div>
      {error && <div className="form-error">{error}</div>}
      {items === null ? <div className="meta">Loading…</div> :
       items.length === 0 ? <div className="empty">No diagnoses yet. Your questions and answers will appear here.</div> : (
        <ul className="history">
          {shown.map((h) => (
            <li key={h.id}>
              <span className="tile-icon" aria-hidden="true">{icon(h.category)}</span>
              <div className="h-main">
                <div className="meta">{when(h.created_at)}{h.had_photo ? " · 📷 photo" : ""}{h.follow_up_of ? " · ↪ follow-up" : ""}</div>
                <b>{h.question}</b>
                <div className="h-diag">{h.diagnosis}</div>
              </div>
              <div className="h-actions">
                <button className="btn small" onClick={() => open(h.id, false)}>Open</button>
                <button className="btn ghost small" onClick={() => open(h.id, true)} title="It didn't fix it? Ask a follow-up">Follow up</button>
                <button className="link danger" onClick={async () => { await deleteHistory(h.id); load(); }} aria-label="Delete">Delete</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
