import { useEffect, useRef, useState } from "react";
import { profile, switchKey, userId } from "../api/client";
import Icon from "./Icon";

type Counts = { history: number; appliances: number; furniture: number };
const summary = (c: Counts) =>
  `${c.history} answer${c.history === 1 ? "" : "s"} · ${c.appliances} appliance${c.appliances === 1 ? "" : "s"} · ` +
  `${c.furniture} piece${c.furniture === 1 ? "" : "s"} of furniture`;

/**
 * Personal key: the anonymous id this browser's data is saved under. Copy it to another browser,
 * phone or computer to get the same history, appliances and furniture there.
 */
export default function KeyMenu() {
  const [open, setOpen] = useState(false);
  const [mine, setMine] = useState<Counts | null>(null);
  const [other, setOther] = useState("");
  const [found, setFound] = useState<Counts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const key = userId();
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    profile(key).then(setMine).catch(() => setMine(null));
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open, key]);

  async function copy() {
    try { await navigator.clipboard.writeText(key); }
    catch {                                   // http on a LAN address: no clipboard API, select the text instead
      const el = document.getElementById("my-key");
      if (el) { const r = document.createRange(); r.selectNodeContents(el); window.getSelection()?.removeAllRanges(); window.getSelection()?.addRange(r); }
    }
    setCopied(true); setTimeout(() => setCopied(false), 1500);
  }

  async function check() {
    setError(null); setFound(null);
    try { setFound(await profile(other.trim())); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }

  return (
    <div className="keymenu" ref={box}>
      <button className="key-btn" onClick={() => setOpen(!open)} aria-expanded={open} title="Your personal key">
        <Icon name="key" size={17} />
      </button>
      {open && (
        <div className="key-panel" role="dialog" aria-label="Personal key">
          <h3>Your personal key</h3>
          <p className="meta">Your answers, appliances and furniture are saved under this key. Use it on another browser, phone or
            computer to see the same things there.</p>
          <div className="key-row">
            <code id="my-key">{key}</code>
            <button className="button subtle" onClick={copy}><Icon name={copied ? "check" : "copy"} size={14} /> {copied ? "Copied" : "Copy"}</button>
          </div>
          {mine && <p className="meta">Saved now: {summary(mine)}.</p>}
          <div className="key-sep" />
          <label htmlFor="other-key">Use a key from another device</label>
          <div className="key-row">
            <input id="other-key" className="input mono" value={other} onChange={(e) => { setOther(e.target.value); setFound(null); }}
                   placeholder="u_…" autoComplete="off" spellCheck={false} />
            <button className="button subtle" onClick={check} disabled={!other.trim() || other.trim() === key}>Check</button>
          </div>
          {error && <p className="form-error">{error}</p>}
          {found && (
            <div className="key-found">
              <p>This key has {summary(found)}.</p>
              <button className="button primary" onClick={() => switchKey(other)}>Use this key here</button>
              <p className="foot">This browser's current key stays valid: copy it first if you want to come back to it.</p>
            </div>
          )}
          <p className="foot warn-foot"><Icon name="warning" size={13} /> Keep your key private, like a password: anyone who has it can see
            what you saved. The data lives on the HomeFix server, so the server must be running.</p>
        </div>
      )}
    </div>
  );
}
