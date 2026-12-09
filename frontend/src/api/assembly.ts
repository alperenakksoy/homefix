/** IKEA assembly instructions: fetched by article number (Python API) or read from a label photo (n8n). */
import { shrinkImage } from "./client";

export interface AssemblyPage { n: number; kind: "cover" | "safety" | "step" | "blank"; image_url: string }
export interface AssemblyManual {
  id: string; article: string; article_display: string; title: string; image: string | null; url: string;
  pdfs: string[]; pages: AssemblyPage[]; step_pages: number; text_chars_on_step_pages: number;
}
export type AssemblySummary = Pick<AssemblyManual, "id" | "article" | "article_display" | "title" | "image" | "url" | "step_pages">;
export interface PageMatch { n: number; similarity: number; image_url: string }

async function json<T>(r: Response, what: string): Promise<T> {
  if (!r.ok) {
    let msg = `${what} failed (HTTP ${r.status}).`;
    try { const j = await r.json(); if (j.detail) msg = String(j.detail); } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return r.json();
}

export const listAssembly = async () => json<AssemblySummary[]>(await fetch("/assembly"), "Loading");
export const getAssembly = async (ref: string) =>
  json<AssemblyManual>(await fetch(`/assembly/${encodeURIComponent(ref.trim())}`), "Fetching the instructions");

async function toBase64(file: File): Promise<string> {
  const blob = await shrinkImage(file, 1024);
  const buf = new Uint8Array(await blob.arrayBuffer());
  let s = "";
  for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return btoa(s);
}

/** Photo of where you are -> the 3 instruction pages that look most like it (CLIP). */
export async function matchAssembly(article: string, photo: File): Promise<PageMatch[]> {
  const r = await fetch(`/assembly/${article}/match`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ image_b64: await toBase64(photo), k: 3 }),
  });
  return (await json<{ results: PageMatch[] }>(r, "Matching the photo")).results;
}

/** Photo of the white IKEA label -> article number (one vision-model call in n8n workflow 05). */
export async function identifyLabel(photo: File): Promise<{ article: string | null; product_name: string | null }> {
  const form = new FormData();
  form.append("image", await shrinkImage(photo, 1280), "label.jpg");
  return json(await fetch("/api/assembly-identify", { method: "POST", body: form }), "Reading the label");
}
