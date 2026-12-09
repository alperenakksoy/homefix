// Needs Google Chrome and: (cd docs/guide && npm install --no-save puppeteer-core@23). Chrome path below is for macOS.
import puppeteer from "puppeteer-core";
const [htmlPath, pdfPath] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: "new", protocolTimeout: 240000 });
const p = await b.newPage();
await p.goto("file://" + htmlPath, { waitUntil: "load", timeout: 120000 });
await p.pdf({
  path: pdfPath, format: "A4", printBackground: true, preferCSSPageSize: true,
  displayHeaderFooter: true,
  headerTemplate: "<span></span>",
  footerTemplate: `<div style="width:100%;font:8px -apple-system,Helvetica,sans-serif;color:#86868b;padding:0 16mm;display:flex;justify-content:space-between">
    <span>HomeFix · Build, run, teach</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`,
});
console.log("pdf written");
await b.close();
