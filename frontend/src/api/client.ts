/**
 * Single entry point the UI uses to talk to "the backend".
 * VITE_API_MODE=mock (default) -> canned data. VITE_API_MODE=real -> FastAPI.
 *
 * LEARN: the UI never imports mock.ts directly. Swapping mock for real is a
 * one-line env change, and no component has to change.
 */
import { mockDiagnose, mockListCategories, mockListManuals, mockUploadManual } from "./mock";
import type { Appliance, Category, CoverageNote, Suggestion, DiagnoseRequest, DiagnoseResponse, HistoryEntry, HistoryItem, Manual, PhotoRead, UploadManualRequest } from "./types";

const MODE = import.meta.env.VITE_API_MODE ?? "mock";

/** Turn a FastAPI error ({"detail": "..."}) into a readable message. */
async function errorText(r: Response, what: string): Promise<string> {
  try { const j = await r.json(); if (j.detail) return String(j.detail); } catch { /* not JSON */ }
  return `${what} failed (HTTP ${r.status}). Is the HomeFix API running?`;
}

export async function listCategories(): Promise<Category[]> {
  if (MODE === "mock") return mockListCategories();
  const r = await fetch("/api/categories");
  if (!r.ok) throw new Error(await errorText(r, "Loading categories"));
  return r.json();
}

export async function listManuals(): Promise<Manual[]> {
  if (MODE === "mock") return mockListManuals();
  const r = await fetch("/api/manuals");
  if (!r.ok) throw new Error(await errorText(r, "Loading manuals"));
  return r.json();
}

/** Upload a PDF manual; it is indexed before this resolves (can take ~30 s). */
export async function uploadManual(req: UploadManualRequest): Promise<Manual> {
  if (MODE === "mock") return mockUploadManual(req);
  const form = new FormData();
  form.append("file", req.file);
  form.append("brand", req.brand);
  form.append("model", req.model);
  if (req.category) form.append("category", req.category);
  if (req.new_category) form.append("new_category", req.new_category);
  const r = await fetch("/api/manuals", { method: "POST", body: form });
  if (!r.ok) throw new Error(await errorText(r, "Upload"));
  return r.json();
}

/**
 * Phone photos are 3-8 MB; the vision model accepts ~4 MB and only needs to read
 * a display. Downscale to max 1280 px JPEG in the browser before uploading.
 */
export async function shrinkImage(file: File, maxSide = 1280): Promise<Blob> {
  let bmp: ImageBitmap;
  try {
    // Turn the pixels upright HERE: the canvas copy below drops the EXIF "rotate" tag phones rely on.
    bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    const heic = /hei[cf]$/i.test(file.name) || /hei[cf]/i.test(file.type);
    throw new Error(heic
      ? "This browser can't open HEIC photos. Send it as JPEG: on iPhone, Settings › Camera › Formats › Most Compatible, or take a screenshot of the photo and send that."
      : "That file couldn't be opened as a photo. Try a JPEG or PNG.");
  }
  const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bmp.width * scale);
  canvas.height = Math.round(bmp.height * scale);
  canvas.getContext("2d")!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve) => canvas.toBlob((b) => resolve(b ?? file), "image/jpeg", 0.85));
}

/** Step 1 with a photo: only READ it (CLIP + vision model, codes checked against the manuals), so the
 *  user can confirm or correct what was read before anything is searched. No answer LLM call. */
export async function readPhoto(image: File, category: string | null, text: string): Promise<PhotoRead> {
  if (MODE === "mock") {
    return { read: { error_code: "E21", raw_code: null, brand: "Bosch", model: null, appliance_type: category,
                     description: "The display shows E:21." },
             readable: true, quality: { issues: [], advice: [] }, notes: [], known_codes: ["E15", "E21", "E24"] };
  }
  const form = new FormData();
  form.append("text", text);
  if (category) form.append("appliance_type", category);
  form.append("read_only", "1");
  form.append("client_id", liveId());
  form.append("image", await shrinkImage(image), "photo.jpg");
  const r = await fetch("/api/diagnose", { method: "POST", body: form });
  if (!r.ok) throw new Error(`The assistant is not reachable (HTTP ${r.status}). Is n8n running?`);
  return r.json();
}

export async function diagnose(req: DiagnoseRequest, onStep: (i: number) => void): Promise<DiagnoseResponse> {
  if (MODE === "mock") return mockDiagnose(req, onStep);

  // multipart/form-data because we send a file AND text fields
  const form = new FormData();
  form.append("text", req.text);
  form.append("manual_ids", JSON.stringify(req.manual_ids));
  if (req.category) form.append("appliance_type", req.category);
  if (req.memory) form.append("memory", req.memory);
  if (req.follow_up) form.append("follow_up", req.follow_up);
  form.append("client_id", liveId());   // lets the live architecture page follow this browser's questions
  if (req.confirmed_photo) form.append("confirmed_photo", JSON.stringify(req.confirmed_photo));  // read once already
  else if (req.image) form.append("image", await shrinkImage(req.image), "photo.jpg");
  // The real backend answers in one go, so advance the progress steps on a timer
  // (stopping before the last one) until the answer arrives.
  let step = 0;
  onStep(step);
  const timer = setInterval(() => { if (step < 3) onStep(++step); }, 1200);
  try {
    const r = await fetch("/api/diagnose", { method: "POST", body: form });
    if (!r.ok) throw new Error(`The assistant is not reachable (HTTP ${r.status}). Is n8n running?`);
    return await r.json();
  } finally {
    clearInterval(timer);
  }
}

// --------------------------------------------------------------------------- //
// History + memory. No accounts: one anonymous id per browser (localStorage).
// In mock mode they are kept in localStorage only.
// --------------------------------------------------------------------------- //
/** crypto.randomUUID needs https/localhost; teammates on plain http (LAN IP) get getRandomValues. */
function randomHex(n: number): string {
  if (crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "").slice(0, n);
  return Array.from(crypto.getRandomValues(new Uint8Array(n)), (b) => (b % 16).toString(16)).join("");
}

/**
 * A second anonymous id, ONLY for the live architecture page. It is broadcast to every viewer
 * (so pages can tell "your" questions from others'), so it must not be the userId, which unlocks
 * this browser's history and saved appliances.
 */
export function liveId(): string {
  let id = localStorage.getItem("homefix_live");
  if (!id) { id = "l_" + randomHex(16); localStorage.setItem("homefix_live", id); }
  return id;
}

export function userId(): string {
  let id = localStorage.getItem("homefix_user");
  if (!id) { id = "u_" + randomHex(20); localStorage.setItem("homefix_user", id); }
  return id;
}
const q = () => `user_id=${encodeURIComponent(userId())}`;
const local = <T,>(key: string, init: T): T => JSON.parse(localStorage.getItem(key) ?? JSON.stringify(init));
const saveLocal = (key: string, v: unknown) => localStorage.setItem(key, JSON.stringify(v));

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method, headers: body ? { "Content-Type": "application/json" } : undefined,
                                body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) throw new Error(await errorText(r, `${method} ${path.split("?")[0]}`));
  return r.json();
}

export async function listHistory(): Promise<HistoryItem[]> {
  if (MODE === "mock") return local<HistoryEntry[]>("mock_history", []);
  return call("GET", `/api/history?${q()}`);
}
export async function getHistory(id: string): Promise<HistoryEntry> {
  if (MODE === "mock") return local<HistoryEntry[]>("mock_history", []).find((h) => h.id === id)!;
  return call("GET", `/api/history/${id}?${q()}`);
}
export async function saveHistory(e: { question: string; response: DiagnoseResponse; category?: string | null;
                                       had_photo: boolean; follow_up_of?: string | null }): Promise<string> {
  if (MODE === "mock") {
    const id = Math.random().toString(36).slice(2, 10);
    const h: HistoryEntry = { id, created_at: Date.now() / 1000, diagnosis: e.response.diagnosis, confidence: e.response.confidence, ...e };
    saveLocal("mock_history", [h, ...local<HistoryEntry[]>("mock_history", [])]);
    return id;
  }
  return (await call<{ id: string }>("POST", "/api/history", { user_id: userId(), ...e })).id;
}
export async function deleteHistory(id?: string): Promise<void> {
  if (MODE === "mock") { saveLocal("mock_history", id ? local<HistoryEntry[]>("mock_history", []).filter((h) => h.id !== id) : []); return; }
  await call("DELETE", id ? `/api/history/${id}?${q()}` : `/api/history?${q()}`);
}

export async function listAppliances(): Promise<Appliance[]> {
  if (MODE === "mock") return local<Appliance[]>("mock_appliances", []);
  return call("GET", `/api/memory?${q()}`);
}
export async function saveAppliance(a: Omit<Appliance, "id" | "learned"> & { id?: string }): Promise<void> {
  if (MODE === "mock") {
    const all = local<Appliance[]>("mock_appliances", []).filter((x) => x.id !== a.id);
    saveLocal("mock_appliances", [{ ...a, id: a.id ?? Math.random().toString(36).slice(2, 10), learned: false }, ...all]);
    return;
  }
  const { id, ...body } = a;
  await call(id ? "PUT" : "POST", id ? `/api/memory/${id}` : "/api/memory", { user_id: userId(), ...body });
}
export async function deleteAppliance(id: string): Promise<void> {
  if (MODE === "mock") { saveLocal("mock_appliances", local<Appliance[]>("mock_appliances", []).filter((x) => x.id !== id)); return; }
  await call("DELETE", `/api/memory/${id}?${q()}`);
}

/** The short note sent to the agent, e.g. "The user's dishwasher: Bosch SHX9PCL5N (kitchen)". */
export function memoryNote(apps: Appliance[], category: string | null): string {
  const mine = apps.filter((a) => a.category === category).slice(0, 2);
  if (!mine.length) return "";
  return `The user's ${category}: ` + mine.map((a) => {
    const name = [a.brand, a.model].filter(Boolean).join(" ") || a.category;
    const extra = [a.nickname, a.notes].filter(Boolean).join("; ");
    return extra ? `${name} (${extra})` : name;
  }).join(" | ");
}

/** As the user types: answerable questions from the manuals + what will (not) be searched. */
export async function suggest(q: string, category: string | null, signal?: AbortSignal):
    Promise<{ suggestions: Suggestion[]; coverage: CoverageNote[] }> {
  if (MODE === "mock") return { suggestions: [], coverage: [] };
  const params = new URLSearchParams({ q });
  if (category) params.set("category", category);
  const r = await fetch(`/suggest?${params}`, { signal });
  if (!r.ok) return { suggestions: [], coverage: [] };
  return r.json();
}

/** Counts of what is saved under a personal key. */
export async function profile(key: string): Promise<{ history: number; appliances: number; furniture: number }> {
  const r = await fetch(`/profile?user_id=${encodeURIComponent(key)}`);
  if (!r.ok) throw new Error(r.status === 400 ? "That doesn't look like a HomeFix key." : `Checking the key failed (HTTP ${r.status}).`);
  return r.json();
}

/** Use another device's key in this browser: its history, appliances and furniture appear here. */
export function switchKey(key: string): void {
  localStorage.setItem("homefix_user", key.trim());
  window.location.reload();
}
