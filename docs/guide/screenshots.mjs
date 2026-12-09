// Screenshots for the HomeFix guide (fresh browser profile: no personal history in the images).
// Needs Google Chrome and: (cd docs/guide && npm install --no-save puppeteer-core@23). Chrome path below is for macOS.
import puppeteer from "puppeteer-core";
const [out, stuck] = process.argv.slice(2);
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const b = await puppeteer.launch({ executablePath: CHROME, headless: "new", protocolTimeout: 240000 });
const p = await b.newPage();
await p.setViewport({ width: 1440, height: 1000, deviceScaleFactor: 1.5 });
const errs = []; p.on("pageerror", (e) => errs.push(String(e)));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const click = (sel, text) => p.evaluate((s, t) => [...document.querySelectorAll(s)].find((x) => x.textContent.includes(t)).click(), sel, text);
const shot = async (name, el, opts = {}) => {
  const target = el ? await p.$(el) : p;
  await target.screenshot({ path: `${out}/${name}.png`, ...opts });
  console.log("saved", name);
};
const nav = (t) => click(".segmented button, .segmented a", t);
const pin = () => p.addStyleTag({ content: ".topbar{position:static!important}" });

// ---------- Diagnose ----------
await p.goto("http://localhost:5173", { waitUntil: "networkidle0" }); await pin();
await click(".tile", "Dishwasher"); await wait(900);
await shot("s01-diagnose", null);
await p.type("#q", "my LG dishwasher E99 not draining", { delay: 10 }); await wait(900);
await shot("s02-coverage", "main.grid > div:first-child .card:last-child");
await p.evaluate(() => { document.querySelector("#q").select(); });
await p.keyboard.type("My Bosch dishwasher shows E:21-30 alternately"); await wait(500);
await p.click(".btn");
await p.waitForFunction(() => document.querySelector("ol.checklist"), { timeout: 120000, polling: 500 });
await wait(800);
await shot("s03-answer", "main.grid > div:last-child");
await p.evaluate(() => { const d = document.querySelector("details.trace"); d.open = true; d.scrollIntoView(); }); await wait(400);
await shot("s04-trace", "details.trace");

// ---------- Assembly ----------
await nav("Assembly"); await p.waitForSelector(".enrol input"); await wait(600);
await shot("s05-assembly", null);
for (const [ref, room] of [["https://www.ikea.com/de/en/p/billy-bookcase-white-00263850/", "Living room"],
                           ["802.758.87", "Office"],
                           ["https://www.ikea.com/de/en/assembly_instructions/malm-chest-of-4-drawers-white__AA-1972340-2-2.pdf https://www.ikea.com/de/en/assembly_instructions/malm-chest-of-4-drawers-white__AA-2022890-7-100.pdf https://www.ikea.com/de/en/manuals/malm-chest-of-4-drawers-white__AA-2180177-2-2.pdf", "Bedroom"]]) {
  await p.evaluate(() => { document.querySelector(".enrol input").value = ""; });
  await p.type(".enrol input", ref);
  await p.evaluate(() => { document.querySelector(".enrol input.room").value = ""; });
  await p.type(".enrol input.room", room);
  const before = await p.$$eval(".asm-card", (x) => x.length);
  await p.click(".enrol .button.primary");
  await p.waitForFunction((n) => document.querySelectorAll(".asm-card").length > n, { timeout: 180000, polling: 500 }, before);
}
await wait(800);
await shot("s06-my-furniture", ".asm-recent");
await p.evaluate(() => [...document.querySelectorAll(".asm-card")].find((c) => c.textContent.includes("BILLY")).querySelector(".asm-open").click());
await p.waitForSelector(".viewer .facts", { timeout: 60000 }); await wait(1200);
await shot("s07-viewer", null, { fullPage: true });
const up = await p.$("#where-photo"); await up.uploadFile(stuck);
await p.waitForFunction(() => document.querySelector(".match-list"), { timeout: 60000, polling: 500 }); await wait(800);
await shot("s08-where", ".side .card");
await click(".segmented.mode button", "Take apart"); await wait(600);
await shot("s09-apart", ".viewer", { });

// ---------- Live architecture page ----------
await p.goto("http://localhost:5173/architecture", { waitUntil: "domcontentloaded" }); await pin(); await wait(2500);
await p.type(".ap-ask input", "my washer won't drain, water stays in the tub");
await p.select(".ap-ask select", "washer");
await p.click(".ap-ask .button.primary");
await p.waitForFunction(() => document.querySelector(".pnode.k-llm.s-run"), { timeout: 60000, polling: 100 })
  .then(() => shot("s10-arch-llm-running", ".canvas-card")).catch(() => console.log("missed running"));
await p.waitForFunction(() => document.querySelector(".pnode.k-llm.s-done, .pnode.k-llm.s-warn"), { timeout: 120000, polling: 500 });
await wait(1500);
await shot("s11-arch-top", null);
for (const [name, node] of [["s12-arch-understand", "Understand"], ["s13-arch-retrieve", "Retrieve"], ["s14-arch-rerank", "Rerank"],
                            ["s15-arch-compress", "Compress"], ["s16-arch-generate", "Generate"], ["s17-arch-verify", "Verify"]]) {
  await click(".pnode", node); await wait(500);
  await shot(name, ".canvas-card");
}
await shot("s18-arch-index", ".ap .panel");
await shot("s19-arch-runs", ".runs-bar");
console.log(errs.length ? "ERRORS\n" + errs.join("\n") : "no page errors");
const uid = await p.evaluate(() => localStorage.getItem("homefix_user"));
console.log("doc browser user:", uid);
await b.close();
