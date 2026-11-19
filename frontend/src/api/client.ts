/**
 * Single entry point the UI uses to talk to "the backend".
 * VITE_API_MODE=mock (default) -> canned data. VITE_API_MODE=real -> FastAPI.
 *
 * LEARN: the UI never imports mock.ts directly. Swapping mock for real is a
 * one-line env change, and no component has to change.
 */
import { mockDiagnose, mockListManuals } from "./mock";
import type { DiagnoseRequest, DiagnoseResponse, Manual } from "./types";

const MODE = import.meta.env.VITE_API_MODE ?? "mock";

export async function listManuals(): Promise<Manual[]> {
  if (MODE === "mock") return mockListManuals();
  const r = await fetch("/api/manuals");
  if (!r.ok) throw new Error(`GET /manuals failed: ${r.status}`);
  return r.json();
}

export async function diagnose(req: DiagnoseRequest, onStep: (i: number) => void): Promise<DiagnoseResponse> {
  if (MODE === "mock") return mockDiagnose(req, onStep);

  // multipart/form-data because we send a file AND text fields
  const form = new FormData();
  form.append("text", req.text);
  form.append("manual_ids", JSON.stringify(req.manual_ids));
  if (req.image) form.append("image", req.image);
  const r = await fetch("/api/diagnose", { method: "POST", body: form });
  if (!r.ok) throw new Error(`POST /diagnose failed: ${r.status}`);
  return r.json();
}
