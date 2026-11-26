import type { HelpLink } from "../api/types";

const ICON: Record<HelpLink["kind"], string> = { reddit: "💬", youtube: "▶", ifixit: "🔧" };

/** "Find more help" buttons: ready-made searches on Reddit / YouTube / iFixit. */
export default function HelpLinks({ links }: { links?: HelpLink[] }) {
  if (!links || links.length === 0) return null;
  return (
    <section className="card">
      <h2>Find more help</h2>
      <div className="help">
        {links.map((l) => (
          <a key={l.url} className={"help-btn " + l.kind} href={l.url} target="_blank" rel="noopener noreferrer">
            <span aria-hidden="true">{ICON[l.kind]}</span> {l.label} ↗
          </a>
        ))}
      </div>
      <div className="meta hint">Opens a search in a new tab. Community advice is not checked by us.</div>
    </section>
  );
}
