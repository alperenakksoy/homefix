import type { DiagnoseRequest, DiagnoseResponse, Manual } from "./types";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export const MOCK_MANUALS: Manual[] = [
  { id: "bosch-wan28", name: "Bosch WAN28 Washer", pages: 112, brand: "Bosch", appliance_type: "washer" },
  { id: "samsung-rf28", name: "Samsung RF28 Fridge", pages: 88, brand: "Samsung", appliance_type: "fridge" },
  { id: "miele-g7100", name: "Miele G7100 Dishwasher", pages: 96, brand: "Miele", appliance_type: "dishwasher" },
];

export const MOCK_RESPONSE: DiagnoseResponse = {
  diagnosis: "Blocked drain pump / filter (error E18)",
  confidence: 0.86,
  extracted: { error_code: "E18", brand: "Bosch", appliance_type: "washer" },
  steps: [
    { text: "Unplug the machine and close the water tap.", citations: ["manual:p31"] },
    { text: "Open the bottom service flap, place a shallow tray, and drain residual water through the small hose.", citations: ["manual:p32"] },
    { text: "Unscrew and clean the pump filter; look for socks, coins, lint.", citations: ["manual:p32", "forum:r1"] },
    { text: "Check the drain hose for kinks and that it is not above 100 cm.", citations: ["manual:p33"] },
    { text: "If E18 returns within days, the pump impeller may be cracked: replace the drain pump (~30 EUR).", citations: ["forum:r2"] },
  ],
  safety_note: "Disconnect power before opening any panel. If you smell burning or the pump hums but never turns, stop and call a technician.",
  manual_evidence: [
    {
      id: "manual:p31", manual_name: "Bosch WAN28", page: 31, section: "5.2 Error codes", kind: "table",
      table: { rows: [["Code", "Cause", "Action"], ["E17", "Water inlet", "Check tap, hose"], ["E18", "Drain pump blocked", "Clean pump filter"], ["E23", "Leak detected", "Call service"]], highlight_row: 2 },
    },
    { id: "manual:p32", manual_name: "Bosch WAN28", page: 32, section: "5.3 Cleaning the pump", kind: "paragraph", text: "Open the service flap. Drain residual water. Turn the filter counter-clockwise and remove foreign objects." },
    { id: "manual:p33", manual_name: "Bosch WAN28", page: 33, section: "5.3 Cleaning the pump", kind: "paragraph", text: "The drain hose must not be kinked and must be at most 100 cm above the floor." },
  ],
  forum_evidence: [
    { id: "forum:r1", source: "reddit", url: "https://example.com/r1", excerpt: "E18 on Bosch, pump filter had a sock stuck in it. Cleaned it, fixed.", resolved: true, score: 41, similarity: 0.91 },
    { id: "forum:r2", source: "reddit", url: "https://example.com/r2", excerpt: "Filter clean but E18 came back a week later. Impeller cracked, replaced pump.", resolved: true, score: 17, similarity: 0.84 },
  ],
  trace: [
    { title: "Reading photo", detail: "VLM extracts: error code E18, brand Bosch, washer" },
    { title: "Routing", detail: "Intent = error diagnosis → query manuals + forum" },
    { title: "Searching manual", detail: "Hybrid text + error-code filter → ColPali re-ranks pages → p.31 table" },
    { title: "Searching forum", detail: "12 candidates → filtered resolved + same brand → top 2" },
    { title: "Synthesising", detail: "Drafting steps with citations, running safety check" },
  ],
};

export async function mockListManuals(): Promise<Manual[]> {
  await sleep(150);
  return MOCK_MANUALS;
}

/** Calls onStep(i) as each pipeline step "finishes", like a streaming backend would. */
export async function mockDiagnose(_req: DiagnoseRequest, onStep: (i: number) => void): Promise<DiagnoseResponse> {
  for (let i = 0; i < MOCK_RESPONSE.trace.length; i++) {
    onStep(i);
    await sleep(700);
  }
  return MOCK_RESPONSE;
}
