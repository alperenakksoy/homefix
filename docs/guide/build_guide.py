"""Builds the HomeFix guide: docs/guide/HomeFix_Guide.html, printed to docs/HomeFix_Guide.pdf by print_pdf.mjs.

    pip install pygments                       # once
    node docs/guide/screenshots.mjs docs/guide/img path/to/a/photo.jpg   # app running (see the guide, chapter 8)
    python docs/guide/build_guide.py
    node docs/guide/print_pdf.mjs docs/guide/HomeFix_Guide.html docs/HomeFix_Guide.pdf


Code excerpts are read from the real source files at build time, and the n8n diagrams are drawn
from the workflow JSON, so the guide matches the code it documents.
"""
import ast
import base64
import html
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
from pygments import highlight                                   # noqa: E402
from pygments.formatters import HtmlFormatter                    # noqa: E402
from pygments.lexers import JavascriptLexer, PythonLexer, TypeScriptLexer as TypescriptLexer, BashLexer, YamlLexer  # noqa: E402

ROOT = HERE.parents[1]                      # the repository
IMG = HERE / "img"
COMMIT = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%h · %ad", "--date=short"],
                        capture_output=True, text=True).stdout.strip()


# ----------------------------------------------------------------------------- helpers
def img(name, caption, width="100%"):
    data = base64.b64encode((IMG / f"{name}.png").read_bytes()).decode()
    return (f'<figure><img src="data:image/png;base64,{data}" style="max-width:{width}">'
            f'<figcaption>{caption}</figcaption></figure>')


def code(src, lang="python", title=None, lines=None):
    lexer = {"python": PythonLexer, "js": JavascriptLexer, "ts": TypescriptLexer, "bash": BashLexer,
             "yaml": YamlLexer}[lang]()
    body = highlight(src.rstrip("\n"), lexer, HtmlFormatter(noclasses=True, style="xcode", nowrap=True))
    head = f'<div class="code-title"><span class="dots"><i></i><i></i><i></i></span>{html.escape(title)}' \
           f'{f"<em>lines {lines}</em>" if lines else ""}</div>' if title else ""
    return f'<div class="code">{head}<pre>{body}</pre></div>'


def py_func(path, name, cls=None, start=None, end=None):
    """Source of a function (optionally a slice of its lines, by substring markers)."""
    src = (ROOT / path).read_text()
    tree = ast.parse(src)
    nodes = tree.body
    if cls:
        nodes = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    fn = next(n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    all_lines = src.split("\n")
    lines = all_lines[fn.lineno - 1 - len(fn.decorator_list):fn.end_lineno]
    first = fn.lineno - len(fn.decorator_list)
    if start or end:
        s = next(i for i, l in enumerate(lines) if start in l) if start else 0
        e = next(i for i, l in enumerate(lines) if end in l and i >= s) + 1 if end else len(lines)
        lines, first = lines[s:e], first + s
        # dedent
        ind = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
        lines = [l[ind:] for l in lines]
    return "\n".join(lines), f"{first}–{first + len(lines) - 1}"


def file_slice(path, start, end=None, include_end=True):
    lines = (ROOT / path).read_text().split("\n")
    s = next(i for i, l in enumerate(lines) if start in l)
    e = next(i for i, l in enumerate(lines) if end in l and i > s) if end else len(lines) - 1
    chunk = lines[s:e + (1 if include_end else 0)]
    return "\n".join(chunk), f"{s + 1}–{s + len(chunk)}"


def pc(path, name, title=None, **kw):
    src, lines = py_func(path, name, **kw)
    return code(src, "python", title or path, lines)


# ----------------------------------------------------------------------------- n8n diagrams
KIND = {
    "n8n-nodes-base.webhook": ("Trigger", "#1d1d1f", "#fff"),
    "n8n-nodes-base.respondToWebhook": ("Respond", "#1d1d1f", "#fff"),
    "n8n-nodes-base.code": ("Code", "#6e6e73", "#fff"),
    "n8n-nodes-base.if": ("IF", "#b25000", "#fff"),
    "n8n-nodes-base.wait": ("Wait", "#6e6e73", "#fff"),
    "n8n-nodes-base.httpRequest": ("HTTP", "#0071e3", "#fff"),
    "@n8n/n8n-nodes-langchain.chainLlm": ("LLM chain", "#a347d1", "#fff"),
    "@n8n/n8n-nodes-langchain.lmChatGroq": ("Groq model", "#a347d1", "#fff"),
}


LAYOUT_04 = {   # (column, row): reads like the flow, left to right, top to bottom
    "Webhook": (0, 0), "Prepare input": (1, 0), "Has photo?": (2, 0), "Image retrieval (CLIP)": (3, 0),
    "Read photo (vision LLM)": (4, 0), "Vision busy?": (5, 0), "Wait for vision quota": (6, 0),
    "Collect input": (0, 1), "Only reading the photo?": (1, 1), "1. Understand query": (2, 1), "Gas mentioned?": (3, 1),
    "2. Retrieve (hybrid)": (4, 1), "3. Rerank (cross-encoder)": (5, 1), "Read photo (retry)": (6, 1),
    "Check photo read": (1, 2), "Respond: photo read": (2, 2), "Gas safety answer (no AI)": (3, 2),
    "4. Compress context": (6, 2),
    "Enough evidence?": (0, 3), "Answer cached?": (1, 3), "5. Generate answer (LLM)": (2, 3), "6. Ground answer": (3, 3),
    "Respond to Webhook": (4, 3), "Groq Chat Model": (2, 4),
}


def workflow_svg(path, width=1000, layout=None):
    wf = json.loads((ROOT / path).read_text())
    nodes = [n for n in wf["nodes"] if n["type"] != "n8n-nodes-base.stickyNote"]
    if layout is None:                                   # a straight line in canvas order
        layout = {n["name"]: (i, 0) for i, n in enumerate(sorted(nodes, key=lambda n: n["position"][0]))}
    W, H, GX, GY, pad = 148, 62, 182, 104, 28
    cols = max(c for c, _ in layout.values()) + 1
    rows = max(r for _, r in layout.values()) + 1
    vw, vh = cols * GX - (GX - W) + 2 * pad, rows * GY - (GY - H) + 2 * pad

    def box(name):
        c, r = layout[name]
        return pad + c * GX, pad + r * GY

    by = {n["name"]: n for n in nodes}
    parts = [f'<svg viewBox="0 0 {vw} {vh}" xmlns="http://www.w3.org/2000/svg" class="wf">',
             '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
             '<path d="M0,0L10,5L0,10z" fill="#86868b"/></marker></defs>']
    for src, kinds in wf["connections"].items():
        if src not in layout:
            continue
        for kind, outs in kinds.items():
            for oi, targets in enumerate(outs):
                for tg in targets:
                    if tg["node"] not in layout:
                        continue
                    x1, y1 = box(src)
                    x2, y2 = box(tg["node"])
                    lab = None
                    if kind == "ai_languageModel":
                        parts.append(f'<path d="M{x1 + W / 2},{y1} L{x2 + W / 2},{y2 + H}" stroke="#a347d1" stroke-width="1.6" '
                                     f'stroke-dasharray="5 4" fill="none" marker-end="url(#ar)"/>')
                        continue
                    if y1 == y2 and x2 - x1 == GX:                             # neighbours on a row
                        sx, sy, ex, ey = x1 + W, y1 + H / 2, x2, y2 + H / 2
                        d = f"M{sx},{sy} L{ex},{ey}"
                    elif y1 == y2 and x2 > x1:                                 # skips boxes: go around the row
                        top = y1 == pad                                        # first row: above it; else below
                        sx, ex = x1 + W / 2 + 18, x2 + W / 2 - 18
                        sy = ey = y1 if top else y1 + H
                        side = sy - 14 if top else sy + 16
                        d = f"M{sx},{sy} L{sx},{side} L{ex},{side} L{ex},{ey}"
                        lab = (sx + 5, side - 3 if top else side + 11)
                    elif y2 > y1 and x2 < x1:                                  # wrap to the next row
                        sx, sy, ex, ey = x1 + W / 2, y1 + H, x2 + W / 2, y2
                        my = (sy + ey) / 2
                        d = f"M{sx},{sy} L{sx},{my} L{ex},{my} L{ex},{ey}"
                    else:                                                      # down / diagonal
                        sx, sy, ex, ey = x1 + W / 2, y1 + H, x2 + W / 2 if x2 == x1 else (x2 if x2 > x1 else x2 + W), y2 + (0 if x2 == x1 else H / 2)
                        d = f"M{sx},{sy} C{sx},{(sy + ey) / 2} {sx},{ey} {ex},{ey}"
                    parts.append(f'<path d="{d}" stroke="#86868b" stroke-width="1.4" fill="none" marker-end="url(#ar)"/>')
                    if by[src]["type"].endswith(".if"):
                        lx, ly = lab or ((sx + 6, sy - 6) if oi == 0 else (sx + 6, sy + 14))
                        parts.append(f'<text x="{lx}" y="{ly}" class="lbl">{"true" if oi == 0 else "false"}</text>')
    for name in layout:
        if name not in by:
            continue
        n = by[name]
        x, y = box(name)
        label, color, fg = KIND.get(n["type"], ("Node", "#86868b", "#fff"))
        parts.append(f'<rect x="{x}" y="{y}" width="{W}" height="{H}" rx="9" fill="#fff" stroke="{color}" stroke-width="1.6"/>')
        parts.append(f'<path d="M{x},{y + 18} V{y + 9} a9,9 0 0 1 9,-9 H{x + W - 9} a9,9 0 0 1 9,9 V{y + 18} Z" fill="{color}"/>')
        parts.append(f'<text x="{x + 9}" y="{y + 13}" class="kind" fill="{fg}">{label}</text>')
        words, line, out = name.split(), "", []
        for wd in words:
            if len((line + " " + wd).strip()) > 20:
                out.append(line); line = wd
            else:
                line = (line + " " + wd).strip()
        out.append(line)
        for i, l in enumerate(out[:2]):
            parts.append(f'<text x="{x + 9}" y="{y + 34 + i * 14}" class="nm">{html.escape(l)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def node_param(path, name, key):
    wf = json.loads((ROOT / path).read_text())
    n = next(n for n in wf["nodes"] if n["name"] == name)
    return n["parameters"][key]


# ----------------------------------------------------------------------------- system diagram
SYSTEM_SVG = """
<svg viewBox="0 0 1000 470" xmlns="http://www.w3.org/2000/svg" class="sys">
 <defs><marker id="a2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
  <path d="M0,0L10,5L0,10z" fill="#86868b"/></marker></defs>
 <g class="box io"><rect x="20" y="30" width="200" height="120" rx="14"/>
  <text x="40" y="62" class="t">Browser</text><text x="40" y="88">App (Diagnose, Assembly,</text>
  <text x="40" y="106">History, My appliances)</text><text x="40" y="130">/architecture live page</text></g>
 <g class="box cf"><rect x="20" y="200" width="200" height="90" rx="14"/>
  <text x="40" y="232" class="t">Cloudflare tunnel</text><text x="40" y="256">optional, for teammates</text>
  <text x="40" y="274">https://…trycloudflare.com</text></g>
 <g class="box vite"><rect x="290" y="30" width="200" height="260" rx="14"/>
  <text x="310" y="62" class="t">Vite dev server :5173</text><text x="310" y="88">serves the React page</text>
  <text x="310" y="112">proxies</text><text x="310" y="134">/api/* → n8n webhooks</text>
  <text x="310" y="154">/rag, /assembly, /suggest,</text><text x="310" y="172">/furniture, /pages → API</text>
  <text x="310" y="196">one address for everything</text></g>
 <g class="box n8n"><rect x="560" y="30" width="200" height="120" rx="14"/>
  <text x="580" y="62" class="t">n8n :5678 (Docker)</text><text x="580" y="88">04 Diagnose (RAG pipeline)</text>
  <text x="580" y="108">05 Assembly: read label</text><text x="580" y="128">orchestrates the stages</text></g>
 <g class="box api"><rect x="560" y="200" width="200" height="190" rx="14"/>
  <text x="580" y="232" class="t">Python API :8000</text><text x="580" y="256">FastAPI, src/homefix/</text>
  <text x="580" y="278">/rag/* stages 1-4, 6</text><text x="580" y="298">/rag/events live stream</text>
  <text x="580" y="318">/assembly, /furniture</text><text x="580" y="338">/suggest, /search_images</text>
  <text x="580" y="358">local models on CPU</text><text x="580" y="376">(bge-small, BM25, MiniLM, CLIP)</text></g>
 <g class="box llm"><rect x="820" y="30" width="160" height="120" rx="14"/>
  <text x="840" y="62" class="t">Groq (cloud)</text><text x="840" y="88">gpt-oss-20b: answer</text>
  <text x="840" y="108">qwen3.8-27b: photos</text><text x="840" y="128">1 call per question</text></g>
 <g class="box db"><rect x="820" y="200" width="160" height="90" rx="14"/>
  <text x="840" y="232" class="t">Qdrant :6333</text><text x="840" y="256">manuals_v2, forum_v2,</text>
  <text x="840" y="274">manual_pages (CLIP)</text></g>
 <g class="box db"><rect x="820" y="310" width="160" height="80" rx="14"/>
  <text x="840" y="340" class="t">SQLite</text><text x="840" y="362">history, appliances,</text><text x="840" y="378">furniture (per user)</text></g>
 <g class="box ext"><rect x="290" y="330" width="200" height="60" rx="14"/>
  <text x="310" y="358" class="t">ikea.com</text><text x="310" y="378">product pages + PDFs</text></g>
 <path d="M220,90 H290" class="ln" marker-end="url(#a2)"/>
 <path d="M120,200 V150" class="ln" marker-end="url(#a2)"/>
 <path d="M220,245 C255,245 255,200 290,200" class="ln" marker-end="url(#a2)"/>
 <path d="M490,90 H560" class="ln" marker-end="url(#a2)"/>
 <path d="M490,230 H560" class="ln" marker-end="url(#a2)"/>
 <path d="M660,150 V200" class="ln" marker-end="url(#a2)"/>
 <path d="M760,90 H820" class="ln llmln" marker-end="url(#a2)"/>
 <path d="M760,245 H820" class="ln" marker-end="url(#a2)"/>
 <path d="M760,350 H820" class="ln" marker-end="url(#a2)"/>
 <path d="M560,360 H490" class="ln" marker-end="url(#a2)"/>
 <text x="500" y="84" class="lbl">question</text><text x="500" y="224" class="lbl">stages, data</text>
 <text x="666" y="180" class="lbl">HTTP per stage</text><text x="766" y="84" class="lbl">LLM</text>
 <text x="500" y="354" class="lbl">fetch once</text>
 <text x="20" y="440" class="note">Everything except Groq and ikea.com runs on one laptop (about 2 GB of RAM). Docker runs Qdrant and n8n;</text>
 <text x="20" y="458" class="note">the API and the Vite server run in two terminals. The tunnel only forwards :5173, so all traffic goes through Vite.</text>
</svg>"""

# ----------------------------------------------------------------------------- content
EVAL = (ROOT / "docs/EVAL_RESULTS.md").read_text()
EVAL_PHOTOS = "\n".join(l for l in (ROOT / "docs/EVAL_PHOTOS.md").read_text().split("\n") if l.startswith("|"))
eval_table = "\n".join(l for l in EVAL.split("\n") if l.startswith("|") and ("Configuration" in l or l.startswith("| v") or l.startswith("|---")))


def md_table(md):
    rows = [r.strip().strip("|").split("|") for r in md.strip().split("\n") if not r.startswith("|---")]
    head, body = rows[0], rows[1:]
    return ("<table><thead><tr>" + "".join(f"<th>{h.strip()}</th>" for h in head) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td>{c.strip()}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table>")


CSS = (HERE / "guide.css").read_text()
S = []
add = S.append

# ---- cover
add(f"""<section class="cover">
<div class="mark"><svg viewBox="0 0 32 32" width="56" height="56"><rect width="32" height="32" rx="8" fill="#0071e3"/>
<path d="M19.6 8.4a5.3 5.3 0 0 0-7 7L6 22v4h4l6.6-6.6a5.3 5.3 0 0 0 7-7l-3.4 3.4-3.2-.8-.8-3.2z" fill="none" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg></div>
<p class="eyebrow">Build · Run · Teach</p>
<h1>HomeFix</h1>
<p class="sub">A multimodal RAG system for home-appliance repair and furniture assembly. How it works, how the code and the n8n
workflows are built, how to run it, how to share it, and how to teach it.</p>
<div class="cover-meta"><div><b>Repository</b>gitlab.hsrw.eu/29796/homefix_murag_project</div>
<div><b>Branch</b>feature/multimodal-agent</div><div><b>Version</b>1.0.0 · {COMMIT}</div></div>
{img("s11-arch-top", "The live architecture page: a real question flowing through the pipeline.")}
</section>""")

# ---- contents
add("""<section class="toc"><h2>Contents</h2><ol>
<li><b>What HomeFix does</b><span>the app in six screens</span></li>
<li><b>The architecture</b><span>components, ports, where the AI is</span></li>
<li><b>RAG, step by step</b><span>chunks and tokens, the six stages, a worked example, photos, the answer cache</span></li>
<li><b>The code</b><span>the important functions, explained</span></li>
<li><b>The n8n workflows</b><span>diagrams, every node, how to build them yourself</span></li>
<li><b>IKEA assembly</b><span>the star feature and its rules</span></li>
<li><b>The live architecture page</b><span>events, several users at once</span></li>
<li><b>Run it on your laptop</b><span>from a fresh clone to a working app</span></li>
<li><b>Share it with Cloudflare</b><span>temporary link, permanent link, what stops it</span></li>
<li><b>Measured results</b><span>retrieval quality, tokens, limits</span></li>
<li><b>Troubleshooting</b><span>problems we hit and their fixes</span></li>
<li><b>Teaching HomeFix</b><span>a lesson plan and exercises</span></li>
<li><b>Reference</b><span>endpoints, settings, files, glossary</span></li>
</ol></section>""")

# ---- 1 what it does
add(f"""<section><p class="eyebrow">1</p><h2>What HomeFix does</h2>
<p class="lead">HomeFix answers repair questions from the <b>official manuals</b>, with every step linked to the page it came from.
It also rebuilds IKEA furniture from the <b>article number</b> on the label, and shows, live, how each answer was produced.</p>
<div class="grid2">
<div>{img("s01-diagnose", "Diagnose: pick the appliance, describe the problem. Suggestions come from the troubleshooting sections of the manuals that are actually indexed.")}</div>
<div>{img("s02-coverage", "Before searching, HomeFix says what it will search and warns when a brand, device or error code is not covered.")}</div>
</div>
{img("s03-answer", "An answer: diagnosis, cited steps (click a citation to see the page), safety note, manual evidence and community cases.")}
</section>""")
add(f"""<section><div class="grid2">
<div>{img("s05-assembly", "Assembly: type the IKEA article number, paste a link, or photograph the label.", "100%")}</div>
<div>{img("s06-my-furniture", "My furniture: each person saves the products in their home (product link, number or instruction PDFs).")}</div>
</div>
{img("s07-viewer", "The instruction viewer: Assemble / Take apart, filmstrip, Where am I?, and everything else the product page publishes.")}
</section>""")
add(f"""<section><h3>Your data on every device: the personal key</h3>
<div class="grid2"><div>
<p>There are no accounts. The first visit creates an anonymous <b>personal key</b> (e.g. <code>u_3f9a…</code>) stored in that browser;
history, saved appliances and enrolled furniture are saved on the HomeFix server under it. The key button in the header shows the key:
<b>copy it, open HomeFix on another browser, phone or computer, paste it under “Use a key from another device”</b>, check what it
holds, and switch. The same data appears there.</p>
<ul class="facts"><li>Treat the key like a password: whoever has it can read that person's saved data.</li>
<li>The data lives on the server (SQLite file <code>data/homefix.db</code>), so the server must be running; clearing the browser only loses the key, not the data.</li>
<li>The live architecture page uses a <i>separate</i> random id, so showing “You / Someone else” never reveals anyone's personal key.</li></ul>
</div><div>{img("s20-key", "The key menu: copy your key, or check and use one from another device.", "88%")}</div></div>
</section>""")
add(f"""<section><h3>On a phone</h3>
<p>The same page adapts to phones: the sections move to an iOS-style <b>tab bar</b> at the bottom, the key menu opens as a bottom
sheet, inputs use 16 px text (smaller text makes iPhones zoom in), and every button is at least ~40 px tall. The instruction
viewer loads small thumbnails (≈8 KB instead of ≈200 KB per page). On an iPhone, <i>Share → Add to Home Screen</i> installs HomeFix
with its own icon.</p>
{img("s21-phones", "390 × 844 (iPhone): Diagnose, scrolled suggestions, the key sheet, and the instruction viewer.")}
</section>""")

# ---- 2 architecture
add(f"""<section><p class="eyebrow">2</p><h2>The architecture</h2>
<p class="lead">Five programs on one laptop, two cloud services. The language model is called <b>once per question</b>; everything
else (searching, scoring, trimming, checking) is code and small local models.</p>
{SYSTEM_SVG}
<h3>Who does what</h3>
<table><thead><tr><th>Component</th><th>Technology</th><th>Job</th></tr></thead><tbody>
<tr><td>Page</td><td>React + TypeScript (Vite)</td><td>The app and the /architecture page. Talks to one address (:5173).</td></tr>
<tr><td>Orchestration</td><td>n8n (Docker)</td><td>Workflow 04 runs the RAG stages for every question and makes the one LLM call; workflow 05 reads IKEA labels.</td></tr>
<tr><td>Retrieval API</td><td>Python, FastAPI</td><td>Every RAG stage, indexing, IKEA fetching, suggestions, history/memory, live events.</td></tr>
<tr><td>Vector database</td><td>Qdrant (Docker)</td><td>Chunks with a keyword vector (BM25) and a meaning vector (bge-small); page images (CLIP).</td></tr>
<tr><td>Per-user data</td><td>SQLite file</td><td>History, saved appliances, enrolled furniture, keyed by an anonymous browser id.</td></tr>
<tr><td>Language model</td><td>Groq free tier</td><td>Writes the answer from ~300 tokens of selected sources; reads photos of displays and labels.</td></tr>
</tbody></table>
<h3>Where the AI is (and is not)</h3>
<table><thead><tr><th>Step</th><th>Kind</th><th>Model</th><th>Runs</th></tr></thead><tbody>
<tr><td>Understand the question</td><td class="k-rules">Code</td><td>regular expressions</td><td>laptop</td></tr>
<tr><td>Retrieve</td><td class="k-local">Local model</td><td>BM25 + bge-small (384-d) + error-code filter</td><td>laptop CPU</td></tr>
<tr><td>Rerank, pick sentences</td><td class="k-local">Local model</td><td>ms-marco MiniLM cross-encoder (22M)</td><td>laptop CPU</td></tr>
<tr><td>Photo → similar pages</td><td class="k-local">Local model</td><td>CLIP ViT-B/32</td><td>laptop CPU</td></tr>
<tr><td>Write the answer</td><td class="k-llm">Language model</td><td>openai/gpt-oss-20b</td><td>Groq, 1 call</td></tr>
<tr><td>Read a photo / label</td><td class="k-llm">Language model</td><td>qwen/qwen3.8-27b (vision)</td><td>Groq, only with a photo</td></tr>
<tr><td>Verify, confidence, safety</td><td class="k-rules">Code</td><td>rules</td><td>laptop</td></tr>
</tbody></table>
</section>""")

# ---- 3 RAG
add(f"""<section><p class="eyebrow">3</p><h2>RAG, step by step</h2>
<p class="lead"><b>Retrieval-Augmented Generation</b>: before a language model writes anything, the system <i>retrieves</i> passages from
documents it trusts, <i>adds</i> them to the prompt, and the model <i>generates</i> an answer from them, citing them. HomeFix's twist:
the retrieval does almost all the work, and code checks the model's answer afterwards.</p>
<h3>Chunks and tokens</h3>
<div class="callout"><b>A token</b> is the language model's unit of text (about 4 characters). Cloud providers limit tokens per minute,
so tokens are the <b>budget</b>. <b>A chunk</b> is HomeFix's unit of <b>retrieval</b>: a piece of a manual (a troubleshooting entry, a
table, a paragraph) that is embedded, stored, found and cited as a whole. Chunks are <b>measured</b> in tokens (at most 200) but
<b>cut</b> at sentences, headings and whole tables, never in the middle of a sentence.</div>
<h3>Offline: building the index (once)</h3>
<ol class="steps">
<li><b>PDF → blocks.</b> PyMuPDF extracts headings (font ≥ 15% larger than body text), paragraphs, tables (kept whole) and figures.</li>
<li><b>Blocks → chunks.</b> Sentences are packed up to 200 tokens; the last sentence (≤ 30 tokens) is repeated at the start of the next chunk.</li>
<li><b>Chunks → vectors.</b> Each chunk gets a BM25 keyword vector and a 384-number meaning vector, plus its page, section and error codes.</li>
<li><b>Pages → CLIP.</b> Every page is rendered to an image and gets a 512-number CLIP vector (for photo search).</li>
</ol>
{img("s18-arch-index", "The index as the live page shows it: chunk sizes in tokens, cut before 200 at a sentence boundary.", "92%")}
</section>""")
add(f"""<section><h3>Online: one question, six stages</h3>
<table><thead><tr><th>#</th><th>Stage</th><th>What happens</th><th>Kind</th></tr></thead><tbody>
<tr><td>1</td><td>Understand</td><td>Rules extract error codes (E:24 = E-24 = E24), brand, model, appliance; build a keyword query and a meaning query.</td><td class="k-rules">Code</td></tr>
<tr><td>2</td><td>Retrieve</td><td>Three searches: keywords (BM25), meaning (dense), exact error code. Fused by <b>Reciprocal Rank Fusion</b>: score = Σ weight ÷ (60 + rank). Filters (appliance, brand) relax step by step.</td><td class="k-local">Local</td></tr>
<tr><td>3</td><td>Rerank</td><td>A cross-encoder reads question + chunk together: relevance 0–1. Below 0.20 is not evidence.</td><td class="k-local">Local</td></tr>
<tr><td>4</td><td>Compress</td><td>Keep only the error-code window or the best sentences (scored with their context), drop duplicates, pack into 600 tokens, label [S1]…</td><td class="k-local">Local</td></tr>
<tr><td>5</td><td>Generate</td><td>One LLM call. No relevant evidence → no call at all.</td><td class="k-llm">LLM</td></tr>
<tr><td>6</td><td>Verify</td><td>Map [S1] to pages, drop steps citing nothing, measure word support, compute confidence from retrieval scores. LLM down → answer from the manual's own sentences.</td><td class="k-rules">Code</td></tr>
</tbody></table>
<h3>A worked example</h3>
<p>“My Bosch dishwasher shows E:21-30 alternately”, category Dishwasher. Real numbers from the system:</p>
<table class="small"><thead><tr><th>Stage</th><th>Result</th></tr></thead><tbody>
<tr><td>1 Understand</td><td>error_codes = [E21], brand = Bosch, appliance = dishwasher; keywords “alternately E21”</td></tr>
<tr><td>2 Retrieve</td><td>filter “dishwasher + Bosch”; lanes BM25 20, dense 20, code 5; 9 duplicate chunks (sibling Bosch manuals) merged.
SHX9PCL5N p.28: BM25 rank 2 → 1/62, code rank 1 → 2/61; RRF = 0.0489</td></tr>
<tr><td>3 Rerank</td><td>SHX78B75UC p.43 relevance 0.99; final score 1/62 + 1/61 = 0.0325</td></tr>
<tr><td>4 Compress</td><td>one passage, the E:21-30 code window: <b>76 tokens</b> instead of 1,025 for five whole chunks (93% fewer)</td></tr>
<tr><td>5 Generate</td><td>gpt-oss-20b, 105 prompt + 154 system tokens</td></tr>
<tr><td>6 Verify</td><td>confidence 0.35 + 0.6 × 0.99 + 0.1 (exact code) = 1.05, × (0.6 + 0.4 × 0.75 support) → <b>0.94</b></td></tr>
</tbody></table>
{img("s15-arch-compress", "Stage 4 on the live page: the passages that survive compression, the budget meter and the token ledger.")}
</section>""")

add(f"""<section><h3>Photos: reading a display you can trust</h3>
<p>A photo enters before stage 1: CLIP finds manual pages that look like it, and the vision model (the only other model call)
reads the error code, brand and model. A misread code would send retrieval to the wrong page while the answer still looks sure, so
the photo path has its own safeguards, all plain code:</p>
<table class="small"><thead><tr><th>Safeguard</th><th>What it does</th><th>Where</th></tr></thead><tbody>
<tr><td>Upright</td><td>Phones store “rotate 90°” in EXIF; the browser and the API both turn the pixels before anything reads them.</td><td>vision.decode_image, client.ts</td></tr>
<tr><td>Quality check</td><td>Image statistics, no model: too small, dark (judged on the highlights, so a lit display in a dark room passes), washed out, blurry (edge strength after denoising). Shown as advice.</td><td>vision.photo_quality</td></tr>
<tr><td>Fewer image tokens</td><td>Groq bills a flat ~1,700 tokens per image. The manual page goes along only if CLIP similarity ≥ 0.75 (a photo <i>of</i> a page scores 0.86–0.91, a display 0.55–0.63): ~1,900 instead of ~4,300 tokens.</td><td>api.search_images</td></tr>
<tr><td>Rate limit</td><td>Free limit 7,000 image+text tokens/minute ≈ 3 photos. Over it, n8n waits the seconds Groq names and retries once; if that fails too, the answer says so.</td><td>workflow 04</td></tr>
<tr><td>Code correction</td><td>Snap a misread code to the one code in that appliance's manuals that differs only by look-alike characters (O/0, I/1, Z/2, E/F…): “E3O” → E30. Two candidates → no code.</td><td>query.correct_code</td></tr>
<tr><td>User confirmation</td><td>The photo is read first and shown: “Is this what your display shows?” The user corrects it or confirms; the confirmed read is sent instead of the photo, so there is no second vision call.</td><td>PhotoConfirm.tsx, /rag/photo_check</td></tr>
</tbody></table>
<div class="grid2">
<div>{img("s22-photo-confirm", "Step 1 with a photo: what was read, editable, before anything is searched.")}</div>
<div>{img("s23-photo-confirm-phone", "The same on a phone, with the quality check's advice for a dark, blurry photo.", "80%")}</div>
</div>
</section>""")
add(f"""<section>
{pc("src/homefix/rag/query.py", "correct_code", "src/homefix/rag/query.py · misread codes")}
{pc("src/homefix/vision.py", "photo_quality", "src/homefix/vision.py · quality check (no model)")}
</section>""")
add(f"""<section><h3>The answer cache: the same evidence never pays twice</h3>
<p>The free Groq tier allows about 1,000 requests a day, and in a class demo many people ask about the same few codes. After stage 4,
the API builds a key from what <b>decides</b> the answer: appliance, brand, error codes (or the description's keywords when there is
no code), the follow-up, and the <b>exact passages</b> that would be sent. If that key was answered before, n8n's <i>Answer cached?</i>
skips stage 5. The reused text is still the raw model output, so stage 6 grounds it again against the current sources.</p>
{pc("src/homefix/rag/cache.py", "cache_key", "src/homefix/rag/cache.py")}
<ul class="facts">
<li>It hits when a question resolves to the <b>same evidence</b>: the same question again, the same clicked suggestion, the same
confirmed photo. Different wording usually selects slightly different sentences in stage 4 (measured: “Bosch dishwasher E21?” and
“my bosch display flashes E21” did <i>not</i> share a key), and then a new answer is the right thing.</li>
<li>A re-indexed or edited manual changes the passages → new key: an old answer is never reused for new evidence.</li>
<li>Only grounded answers with steps are stored (not errors, not “not found”); entries expire after 14 days, at most 2,000 are kept.</li>
<li>Measured: the confirmed E21 question took one LLM call the first time and <b>0 tokens</b> the second (trace: “5. Generate: cached answer”).</li>
</ul>
</section>""")

# ---- 4 code
add(f"""<section><p class="eyebrow">4</p><h2>The code</h2>
<p class="lead">Every stage is a small Python module in <code>src/homefix/rag/</code>, exposed as one HTTP endpoint in
<code>src/homefix/api.py</code>. Each endpoint takes the state the previous stage returned and adds to it. The excerpts below are
taken from the source files when this guide is built.</p>
<h3>Chunking: sentences packed into a token budget</h3>
{pc("src/homefix/ingestion/chunker.py", "pack_sentences")}
<p class="note">Add whole sentences until the next one would pass 200 tokens; close the chunk; start the next with the last sentence(s)
(≤ 30 tokens) so a fix that spans the boundary is still found.</p>
<h3>Hybrid retrieval: Reciprocal Rank Fusion</h3>
{pc("src/homefix/rag/search.py", "fuse")}
{pc("src/homefix/rag/search.py", "hybrid_search", start="    def run(lane", end='"duplicates_merged"')}
</section>""")
add(f"""<section>
<h3>Reranking: a cross-encoder, fused with the retrieval rank</h3>
{pc("src/homefix/rag/rerank.py", "rerank")}
<p class="note">Measured: ordering by the cross-encoder alone lowered “right page first” from 100% to 79%, so its rank is fused with the
retrieval rank. Its relevance score is used as the gate: answerable questions scored ≥ 0.49, out-of-scope ≤ 0.07.</p>
<h3>Compression: the error-code window</h3>
{pc("src/homefix/rag/context.py", "code_window")}
<h3>Compression: packing into the token budget</h3>
{pc("src/homefix/rag/context.py", "build_context", start="    # Pack into the budget", end="context = ")}
</section>""")
add(f"""<section>
<h3>Verification: steps must cite real sources</h3>
{pc("src/homefix/rag/answer.py", "build_response", start="    steps, dropped, supports", end="mean_sup = ")}
<h3>Confidence comes from retrieval, not from the model</h3>
{pc("src/homefix/rag/answer.py", "confidence")}
<h3>One API stage (they all look like this)</h3>
{pc("src/homefix/api.py", "rag_retrieve")}
</section>""")

# ---- 5 n8n
wf04 = "n8n/workflows/04-diagnose-rag.json"
wf05 = "n8n/workflows/05-assembly-identify.json"
add(f"""<section><p class="eyebrow">5</p><h2>The n8n workflows</h2>
<p class="lead">n8n is the orchestrator: it receives the question from the page, calls each Python stage over HTTP, makes the one
LLM call, and returns the answer. Diagrams below are drawn from the workflow JSON files in <code>n8n/workflows/</code>.</p>
<h3>Workflow 04: Diagnose (RAG pipeline), webhook <code>POST /webhook/diagnose</code></h3>
{workflow_svg(wf04, layout=LAYOUT_04)}
<div class="legend"><span style="--c:#1d1d1f">Trigger / respond</span><span style="--c:#6e6e73">Code</span>
<span style="--c:#b25000">IF</span><span style="--c:#0071e3">HTTP (Python API or Groq)</span><span style="--c:#a347d1">LLM (LangChain)</span>
<span class="dash">model sub-node</span></div>
<table class="small"><thead><tr><th>Node</th><th>Type</th><th>Setting that matters</th></tr></thead><tbody>
<tr><td>Webhook</td><td>Webhook</td><td>POST, path <code>diagnose</code>, Respond: “Using Respond to Webhook node”</td></tr>
<tr><td>Prepare input</td><td>Code</td><td>reads text, category, memory, follow-up, client_id and the photo from the form</td></tr>
<tr><td>Has photo?</td><td>IF</td><td><code>{{{{ $json.image_b64 }}}}</code> is not empty</td></tr>
<tr><td>Image retrieval (CLIP)</td><td>HTTP</td><td>POST <code>http://host.docker.internal:8000/search_images</code></td></tr>
<tr><td>Read photo (vision LLM)</td><td>HTTP + Groq credential</td><td>POST Groq chat completions, model qwen/qwen3.8-27b; the API's small upright photo, + the best page only if CLIP ≥ 0.75</td></tr>
<tr><td>Vision busy? → Wait → Read photo (retry)</td><td>IF, Wait, HTTP</td><td>Groq answered “rate limit”: wait the seconds it names (max 40), read once more</td></tr>
<tr><td>Collect input</td><td>Code</td><td>one JSON body for stage 1 (text + what the photo steps found, or the read the user confirmed)</td></tr>
<tr><td>Only reading the photo?</td><td>IF</td><td><code>read_only</code> request: <i>Check photo read</i> (POST <code>/rag/photo_check</code>) → <i>Respond: photo read</i>; the user confirms, nothing is searched</td></tr>
<tr><td>1. Understand … 4. Compress</td><td>HTTP</td><td>POST <code>…:8000/rag/analyze|retrieve|rerank|context</code>, body <code>{{{{ JSON.stringify($json) }}}}</code></td></tr>
<tr><td>Gas mentioned?</td><td>IF</td><td>regex on the question → fixed safety answer, no AI</td></tr>
<tr><td>Enough evidence?</td><td>IF</td><td><code>{{{{ $json.context.enough_evidence }}}}</code>; false skips the LLM</td></tr>
<tr><td>Answer cached?</td><td>IF</td><td><code>{{{{ $json.context.cache.hit }}}}</code>: same evidence answered before → straight to 6, no LLM call</td></tr>
<tr><td>5. Generate answer (LLM)</td><td>Basic LLM Chain</td><td>prompt <code>{{{{ $json.context.prompt }}}}</code>, system message, <b>On Error: Continue</b></td></tr>
<tr><td>Groq Chat Model</td><td>Groq Chat Model</td><td>openai/gpt-oss-20b, temperature 0.1, max tokens 1024</td></tr>
<tr><td>6. Ground answer</td><td>HTTP</td><td>POST <code>…:8000/rag/answer</code> with state, LLM text/error (or the cached text), skipped and cached flags</td></tr>
</tbody></table>
</section>""")
collect_js = node_param(wf04, "Collect input", "jsCode")
ground_expr = node_param(wf04, "6. Ground answer", "jsonBody")
ground_code = code(ground_expr.lstrip("="), "js", "n8n · 6. Ground answer (HTTP body)")
add(f"""<section>
<h3>The two expressions that tie it together</h3>
{code(collect_js, "js", "n8n · Collect input (Code node)")}
{ground_code}
<p class="note">The LLM node outputs only <code>{{text}}</code> (or <code>{{error}}</code>), so the last node reaches back to
<code>$('4. Compress context')</code> for the state. Four outcomes: the model's text → verified answer; an error (rate limit, retired
model) → answer from the manual's own sentences; the “false” branch of Enough evidence? → “not found”, 0 tokens; a cache hit →
the earlier answer's text, verified again, 0 tokens.</p>
<h3>Workflow 05: Assembly, read an IKEA label, webhook <code>POST /webhook/assembly-identify</code></h3>
{workflow_svg(wf05, 900)}
</section>""")
add("""<section>
<h3>Build workflow 04 yourself in n8n</h3>
<ol class="steps">
<li><b>Credential.</b> Credentials → New → <i>Groq</i> → paste your key from console.groq.com → name it <code>Groq account</code>.</li>
<li><b>Webhook.</b> New workflow → add <i>Webhook</i>: Method POST, Path <code>diagnose</code>, Respond “Using ‘Respond to Webhook’ Node”.</li>
<li><b>Prepare input.</b> Add a <i>Code</i> node (JavaScript): read <code>$input.first().json.body</code> (text, appliance_type, memory,
follow_up, client_id) and the photo with <code>this.helpers.getBinaryDataBuffer(0, key)</code>; return one item.</li>
<li><b>Photo branch.</b> <i>IF</i> “image_b64 is not empty” → true: <i>HTTP Request</i> POST <code>http://host.docker.internal:8000/search_images</code>
→ <i>HTTP Request</i> to Groq (Authentication: Predefined credential type → Groq) with the photo and the best page; false: straight on.</li>
<li><b>Collect input.</b> A <i>Code</i> node both branches lead to; it builds <code>{text, category, memory, follow_up, photo, visual_pages, client_id}</code>.</li>
<li><b>Stages 1–4.</b> Four <i>HTTP Request</i> nodes, POST to <code>/rag/analyze</code>, <code>/rag/retrieve</code>, <code>/rag/rerank</code>,
<code>/rag/context</code>; Body: JSON, value <code>{{ JSON.stringify($json) }}</code>. Insert an <i>IF</i> “Gas mentioned?” after stage 1 whose true
branch goes to a <i>Code</i> node with fixed safety advice.</li>
<li><b>Gate.</b> <i>IF</i> “Enough evidence?” on <code>{{ $json.context.enough_evidence }}</code>.</li>
<li><b>Generate.</b> Add <i>Basic LLM Chain</i>: Prompt “Define below” → <code>{{ $json.context.prompt }}</code>; add a System message
(copy <code>SYSTEM_PROMPT</code> from <code>src/homefix/rag/answer.py</code>); Settings → On Error → <b>Continue</b>. Connect a
<i>Groq Chat Model</i> sub-node (model openai/gpt-oss-20b).</li>
<li><b>Ground.</b> <i>HTTP Request</i> POST <code>/rag/answer</code> with the expression shown above; connect both the LLM node and the IF's false branch to it.</li>
<li><b>Respond.</b> <i>Respond to Webhook</i> → “First incoming item”. Connect the gas node to it too. Save, toggle <b>Active</b>.</li>
</ol>
<div class="callout"><b>Faster:</b> ⋯ → Import from File → <code>n8n/workflows/04-diagnose-rag.json</code>, then pick <i>your</i> Groq credential in
<i>Groq Chat Model</i>, <i>Read photo (vision LLM)</i> and <i>Read photo (retry)</i> (credential ids differ per machine). Only one workflow may own the
<code>diagnose</code> path: deactivate workflow 02 first.</div>
<div class="callout warn"><b>After editing a workflow file, load it with <code>./homefix.sh workflows</code>.</b> Two n8n traps it avoids:
a file without an <code>id</code> is imported as a <i>new, inactive copy</i> (the live workflow keeps running the old version), and
n8n 2.x runs the <i>published</i> version, so an import alone only changes the draft. The command checks the Code nodes, imports with the
right id, publishes and restarts n8n.</div>
</section>""")

# ---- 6 IKEA
add(f"""<section><p class="eyebrow">6</p><h2>IKEA assembly</h2>
<p class="lead">People throw the paper manual away, then move house. IKEA instructions are <b>wordless drawings</b>: the BILLY manual's
step pages contain 251 characters of text in total. Text search finds nothing, which makes this a pure <b>image retrieval</b> problem.</p>
<ol class="steps">
<li><b>Identify.</b> Article number (typed, from a product link, or read from a label photo by workflow 05), or instruction PDF links.
Discontinued products (e.g. MALM 304.035.71) have no product page any more: paste their PDF links <i>together with</i> the number and
HomeFix remembers the pair, so the number works next time.</li>
<li><b>Fetch once.</b> <code>ikea.com/&lt;country&gt;/p/&lt;number&gt;/</code> → the page's product data: all documents (assembly, disassembly,
care), good-to-know notes, materials, care, safety, packaging. Falls back to GB, US, NL, SE when Germany has no page.</li>
<li><b>Index.</b> Drawings → page images → CLIP (cover, safety and blank pages detected and skipped). Care PDFs and product facts → text
chunks, so the Diagnose chat can answer “how do I clean my BILLY?” with a citation.</li>
<li><b>Use.</b> Viewer (Assemble / Take apart), <b>Where am I?</b> (photo → 3 closest pages), My furniture per user.</li>
<li><b>Fast first open.</b> The viewer appears as soon as the pages are rendered (≈6 s for FAXÄLVEN, 8 PDFs and 84 pages, instead
of 42 s); photo search and the text index for the chat are built in the background and switch on by themselves.</li>
</ol>
<div class="callout warn"><b>Playing by IKEA's rules.</b> robots.txt forbids <code>/search/</code> on ikea.com and everything on
<code>web-api.ikea.com</code> (which the second-hand marketplace uses). HomeFix only opens product pages and the PDF files they link,
one product per request, cached afterwards, with an honest User-Agent. The PDFs are IKEA's copyright: they stay on the laptop
(<code>data/ikea/</code> is gitignored). Second-hand listings: the user pastes the listing's instruction PDF links instead.</div>
<div class="grid2"><div>{img("s08-where", "Where am I?: a photo is compared with every drawing; three candidates are shown.")}</div>
<div>{img("s09-apart", "Take apart: IKEA's own disassembly instructions when they exist, otherwise assembly pages in reverse.")}</div></div>
<p class="note">Measured on BILLY and KALLAX with cropped drawings: the right page was among the three shown for 11/12 and 16/28
pages. Real photos of half-built furniture are harder; the interface therefore never claims “you are on step X”.</p>
{pc("src/homefix/ikea.py", "parse_ref")}
</section>""")

# ---- 7 live page
add(f"""<section><p class="eyebrow">7</p><h2>The live architecture page</h2>
<p class="lead"><code>/architecture</code> does not run anything: it <b>listens</b>. Every API stage publishes its result to an event bus;
the page subscribes with Server-Sent Events (or polls once a second when a proxy, like a Cloudflare tunnel, holds the stream back).</p>
{img("s13-arch-retrieve", "Retrieve: the three search lanes and how RRF fuses them. Hover a page to see it in every list.")}
<h3>Several people at once</h3>
<p>Every event carries a <b>run id</b> (created by stage 1, passed along in the state) and the asking browser's <b>live id</b>
(a random id that is <i>not</i> the id that unlocks history). The server keeps the last 10 runs apart; each page follows its own
questions (<i>Mine</i>) or everyone's.</p>
{pc("src/homefix/events.py", "publish", cls="EventBus")}
{img("s19-arch-runs", "Recent questions on the live page, marked You / Someone else, with their live status.", "80%")}
</section>""")
add(f"""<section><div class="grid2">
<div>{img("s14-arch-rerank", "Rerank: relevance bars and the 0.20 threshold.")}</div>
<div>{img("s16-arch-generate", "Generate: the raw model output before verification, its time and input tokens.")}</div>
</div>
{img("s17-arch-verify", "Verify: confidence, word support, and the cited steps the user sees.")}
</section>""")

# ---- 8 run
add("""<section><p class="eyebrow">8</p><h2>Run it on your laptop</h2>
<p class="lead">Needs: macOS/Linux/Windows with Docker Desktop, Python ≥ 3.9, Node ≥ 18, git, and a free Groq API key
(console.groq.com). About 2 GB of RAM while running, ~1 GB of disk for models and data. No GPU.</p>
<h3>Once: install and index</h3>""" + code("""git clone https://gitlab.hsrw.eu/29796/homefix_murag_project.git
cd homefix_murag_project
git checkout feature/multimodal-agent

python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,api,vision]"
pytest                                   # offline tests, should all pass

docker compose up -d                     # Qdrant :6333 and n8n :5678

python scripts/ingest_catalog.py         # download + index the manuals (~15 min first time)
python scripts/seed_sample.py            # community posts
python scripts/index_page_images.py      # CLIP vectors of every page
python scripts/eval_rag.py               # optional: retrieval evaluation -> docs/EVAL_RESULTS.md

cd frontend && cp .env.example .env      # set VITE_API_MODE=real
npm install && cd ..""", "bash", "Terminal") + """
<h3>Once: n8n</h3>
<ol class="steps">
<li>Open <code>http://localhost:5678</code>, create the owner account.</li>
<li>Credentials → New → Groq → paste your key.</li>
<li>Import <code>n8n/workflows/04-diagnose-rag.json</code> and <code>05-assembly-identify.json</code>; select your Groq credential in the
Groq nodes; toggle both <b>Active</b> (and keep 02 inactive).</li>
</ol>
<h3>Every time: one command</h3>""" + code("""./homefix.sh start      # Docker (Qdrant + n8n), API :8000, page :5173 — in the background
./homefix.sh status     # every part, plus: are n8n workflows 04 and 05 active? is 02 off?
./homefix.sh restart    # after changing the code
./homefix.sh stop       # stop API + page   (stop --all: also the Docker containers)
./homefix.sh logs       # follow .run/api.log and .run/web.log""", "bash", "Terminal") + """
<p class="note">The script works on macOS and Linux (Windows: WSL or Git Bash). By hand it is three terminals:
<code>docker compose up -d</code>; <code>uvicorn homefix.api:app --host 0.0.0.0 --port 8000 --app-dir src --timeout-graceful-shutdown 3</code>;
<code>cd frontend &amp;&amp; npm run dev</code>.</p>
""" + """<h3>Check that it works</h3>""" + code("""curl localhost:8000/health                                  # {"ok": true, ...}
curl -X POST localhost:5678/webhook/diagnose \\
     -F "text=My Bosch dishwasher shows E:21-30" -F "appliance_type=dishwasher"
open http://localhost:5173               # the app
open http://localhost:5173/architecture  # the live pipeline view""", "bash", "Terminal") + """
<div class="callout">The first question after starting the API takes a few seconds longer: the local models load on first use.</div>
</section>""")

# ---- 9 cloudflare
add("""<section><p class="eyebrow">9</p><h2>Share it with Cloudflare</h2>
<p class="lead">A Cloudflare Tunnel gives your laptop's <code>:5173</code> a public <b>https</b> address without opening ports on your router.
Because Vite already forwards everything (API, n8n, page images), one tunnel shares the whole system.</p>
<h3>Quick tunnel: a temporary link (no account)</h3>""" + code("""brew install cloudflared                 # Windows: winget install Cloudflare.cloudflared
./homefix.sh share       # = cloudflared tunnel --url http://localhost:5173 (+ keeps the Mac awake)
# prints:  https://<random-words>.trycloudflare.com   ← send this to your team""", "bash", "Terminal") + """
<p><code>frontend/vite.config.ts</code> already allows <code>*.trycloudflare.com</code> (<code>server.allowedHosts</code>); without that,
Vite answers “Blocked request”.</p>
<div class="callout warn"><b>When does the link stop working?</b> Whenever any of these stops: the laptop (sleep or shutdown), Docker
(Qdrant, n8n), the API terminal, the Vite terminal, or the <code>cloudflared</code> terminal. A quick tunnel also gets a
<b>new random address every time it starts</b>, so after a restart you must send the new link. On a Mac, <code>caffeinate -dims</code>
in another terminal keeps the laptop awake while you present.</div>
<h3>Named tunnel: the same address every time</h3>
<p>Needs a free Cloudflare account and a domain whose DNS is on Cloudflare. The laptop must still be on.</p>""" + code("""cloudflared tunnel login                         # opens the browser, pick your domain
cloudflared tunnel create homefix                # creates credentials ~/.cloudflared/<id>.json
cloudflared tunnel route dns homefix homefix.example.com

# ~/.cloudflared/config.yml
tunnel: homefix
credentials-file: /Users/<you>/.cloudflared/<id>.json
ingress:
  - hostname: homefix.example.com
    service: http://localhost:5173
  - service: http_status:404

cloudflared tunnel run homefix                   # https://homefix.example.com""", "bash", "Terminal 4") + """
<p>Add <code>"homefix.example.com"</code> to <code>allowedHosts</code> in <code>vite.config.ts</code>. To restrict who can open it, put the hostname
behind <b>Cloudflare Access</b> (Zero Trust → Access → Applications) with an e-mail allow-list. Check the commands against
Cloudflare's current documentation; the dashboard flow changes from time to time.</p>
<h3>Things to know before you share</h3>
<table><thead><tr><th>Topic</th><th>What happens</th></tr></thead><tbody>
<tr><td>Groq quota</td><td>Everyone uses <i>your</i> key: 8,000 tokens/minute and 1,000 requests/day on the free tier, about 7 questions a minute
for the whole group. Over the limit, answers fall back to the manual's own sentences.</td></tr>
<tr><td>Uploads</td><td>Anyone with the link can upload manuals and enrol furniture. Built-in limits: PDFs up to 50 MB, and per visitor
5 uploads and 10 new IKEA fetches per 10 minutes (opening saved products is free). Share only with the group.</td></tr>
<tr><td>History</td><td>Per browser (anonymous id); people don't see each other's history.</td></tr>
<tr><td>Live page</td><td>Through the tunnel it polls once a second (the tunnel buffers streams): up to 1 s behind.</td></tr>
<tr><td>Always on</td><td>For a link that works when your laptop is off, the stack must run on a server (a university VM or a cloud
VM with Docker): next step for the project.</td></tr>
</tbody></table>
</section>""")

# ---- 10 results
add(f"""<section><p class="eyebrow">10</p><h2>Measured results</h2>
<p class="lead"><code>scripts/eval_rag.py</code>: 21 answerable questions (8 by error code, 2 of them the code alone, 13 in plain words) + 4 out of scope. Gold pages
are computed from error-code payloads or the wording of the troubleshooting entry, not hand-picked. Each row adds one thing.</p>
{md_table(eval_table)}
<ul class="facts">
<li>Hit@1 = the first result is a correct page; MRR = 1/rank of the first correct page, averaged.</li>
<li>Neither keywords nor meaning alone are enough; fused they beat both; the error-code lane solves the rest.</li>
<li>Tokens sent to the LLM: median ~300 instead of ~1,200 for five whole chunks (≈ 80% fewer). A full request is 260–640 input tokens.</li>
<li>The compressed context still contains a correct page for 21/21 questions; 4/4 out-of-scope questions stop before the LLM.</li>
<li>Machine: the whole stack uses about 2 GB of RAM; retrieval + rerank + compression ≈ 1–2 s on a laptop CPU.</li>
</ul>
<h3>Photos: <code>scripts/eval_photos.py</code></h3>
<p>Each photo in <code>data/eval/photos/labels.json</code> goes through the real webhook, like the page sends it, and is scored on the
code, the brand and the manual of the top evidence. The four photos below are <b>synthetic</b> phone shots (angle, glare, noise,
one dark and blurry, one stored sideways with an EXIF tag); real photos are the next step.</p>
{md_table(EVAL_PHOTOS)}
<div class="callout warn"><b>Honest caveats.</b> 21 questions is a small set, and thresholds were chosen on the same set: the numbers are
optimistic. The photo results come from generated photos, not real ones. Next: a held-out set written by someone who hasn't seen the
manuals, real phone photos, and checking that the <i>steps</i> are right, not only the retrieved pages.</div>
</section>""")

# ---- 11 troubleshooting
add("""<section><p class="eyebrow">11</p><h2>Troubleshooting</h2>
<table><thead><tr><th>Symptom</th><th>Cause</th><th>Fix</th></tr></thead><tbody>
<tr><td>Page: “The assistant is not reachable (HTTP 404/500)”</td><td>Workflow 04 inactive, or 02 still owns the <code>diagnose</code> path</td><td>Deactivate 02, activate 04 in n8n.</td></tr>
<tr><td>n8n nodes 1–6 fail with “connection refused”</td><td>Python API not running</td><td>Start terminal 2 (uvicorn).</td></tr>
<tr><td>Answers say “extractive”, LLM node shows an error</td><td>Groq rate limit, or Groq retired the model (“resource not found”)</td><td>Wait a minute; or pick a current model in <i>Groq Chat Model</i>.</td></tr>
<tr><td>API stuck at “Waiting for connections to close”</td><td>An open live page kept a stream open during reload</td><td>Start uvicorn with <code>--timeout-graceful-shutdown 3</code> (streams also end after 60 s).</td></tr>
<tr><td>Tunnel: “Blocked request. This host is not allowed”</td><td>Vite host check</td><td>Add the host to <code>server.allowedHosts</code>.</td></tr>
<tr><td>Live page through the tunnel stays empty</td><td>The tunnel buffers the event stream</td><td>Built in: the page switches to polling after 4 s.</td></tr>
<tr><td>“IKEA has no product page … (checked DE, GB, US, NL, SE)”</td><td>Discontinued product or a part number</td><td>Paste the instruction PDF links instead.</td></tr>
<tr><td>“No IKEA product page …” but you have the PDF</td><td>The number has no product page (discontinued)</td><td>Paste the PDF link(s) and the number together once.</td></tr>
<tr><td>A second-hand IKEA link is refused</td><td><code>web-api.ikea.com</code> forbids automated access</td><td>Copy the listing's “Assembly instructions” PDF link.</td></tr>
<tr><td><code>./homefix.sh status</code> shows a workflow ✗</td><td>Workflow not imported/active, or 02 still active</td><td>Import 04/05 in n8n, select your Groq credential, activate; deactivate 02.</td></tr>
<tr><td>“Too many requests: please wait …”</td><td>Per-visitor limit for uploads / new IKEA fetches</td><td>Wait the time shown; saved products still open.</td></tr>
<tr><td>A question that is only an error code finds nothing</td><td>(fixed in 1.0) the code lane ranked by keywords</td><td>Update to 1.0: the code lane ranks by meaning.</td></tr>
<tr><td>A photo answer is vague, nothing was read</td><td>(fixed in 1.1) the vision call hit Groq's per-minute limit silently</td><td>Built in: wait-and-retry, and a note on the answer. Send photos ~20 s apart.</td></tr>
<tr><td>Workflow edits have no effect</td><td>Imported as a new copy, or only the draft changed</td><td><code>./homefix.sh workflows</code>; delete stray inactive copies in n8n.</td></tr>
<tr><td>“This browser can't open HEIC photos”</td><td>iPhone format on a desktop browser</td><td>iPhone: Settings › Camera › Formats › Most Compatible, or send a screenshot.</td></tr>
<tr><td>“Port 8000 already in use”</td><td>An old API process</td><td><code>lsof -i :8000</code>, stop it.</td></tr>
<tr><td>A question finds nothing</td><td>No manual for that device or brand</td><td>The coverage notes say so; add the manual (Others → upload PDF).</td></tr>
</tbody></table>
</section>""")

# ---- 12 teaching
add("""<section><p class="eyebrow">12</p><h2>Teaching HomeFix</h2>
<p class="lead">A 90-minute session that takes students from “what is RAG” to reading the real pipeline.</p>
<table><thead><tr><th>Time</th><th>Activity</th></tr></thead><tbody>
<tr><td>0–10</td><td>Demo: ask the E:21-30 question in the app with <code>/architecture</code> open on the projector. Ask: <i>where was AI used?</i></td></tr>
<tr><td>10–25</td><td>Chunks vs tokens: show the histogram, then the Compress panel: 2,900 tokens retrieved, 76 sent.</td></tr>
<tr><td>25–45</td><td>Retrieval: open the Retrieve panel; compute one RRF score by hand (1/62 + 2/61). Why does the error-code lane get weight 2?</td></tr>
<tr><td>45–60</td><td>Rerank and verification: why fuse instead of trusting the cross-encoder? Find a step the model invented (low word support).</td></tr>
<tr><td>60–80</td><td>Multimodal: IKEA's wordless manuals; run “Where am I?” with a phone photo; discuss why text search fails.</td></tr>
<tr><td>80–90</td><td>Ethics and limits: robots.txt, copyright, rate limits, small evaluation sets.</td></tr>
</tbody></table>
<h3>Exercises</h3>
<ol class="steps">
<li><b>Ablation.</b> Set the code lane's weight to 1 in <code>LANE_WEIGHT</code> (search.py), re-run <code>scripts/eval_rag.py</code>. What changes?</li>
<li><b>Budget.</b> Change <code>CONTEXT_TOKENS</code> to 300 and to 1,200. Do answers get worse? Cheaper?</li>
<li><b>New evaluation question.</b> Add a question with a <code>gold_regex</code> to <code>data/eval/queries.json</code> for a manual you upload.</li>
<li><b>Threshold.</b> Ask three out-of-scope questions; read their best relevance on the live page. Is 0.20 a good gate?</li>
<li><b>n8n.</b> Rebuild workflow 04 from the steps in chapter 5 without importing it.</li>
<li><b>Images.</b> Photograph a half-built IKEA piece; how often is the right page among the three suggestions?</li>
<li><b>Photos.</b> Photograph three appliance displays (one in a dark room, one with flash), add them to <code>labels.json</code>, run
<code>scripts/eval_photos.py</code>. Which safeguard saved which photo?</li>
</ol>
</section>""")

# ---- 13 reference
add("""<section><p class="eyebrow">13</p><h2>Reference</h2>
<h3>API endpoints (Python, port 8000)</h3>
<table class="small"><thead><tr><th>Endpoint</th><th>Purpose</th></tr></thead><tbody>
<tr><td>POST /rag/analyze · /retrieve · /rerank · /context · /answer</td><td>The RAG stages (state in, state out)</td></tr>
<tr><td>GET /rag/events · /rag/events/poll · /rag/stats</td><td>Live stream, polling fallback, index facts</td></tr>
<tr><td>GET /suggest?q=&amp;category=</td><td>Suggestions and coverage notes while typing</td></tr>
<tr><td>POST /search_images</td><td>CLIP: photo or text → similar manual pages; for a photo also its quality and a small upright copy for the vision model</td></tr>
<tr><td>POST /rag/photo_check</td><td>What a photo shows (code checked against the manuals), for the user to confirm</td></tr>
<tr><td>GET /assembly/{number|link} · POST /assembly/{number}/match</td><td>IKEA instructions; photo → closest pages</td></tr>
<tr><td>GET/POST/DELETE /furniture</td><td>A user's enrolled IKEA products</td></tr>
<tr><td>GET /manuals · POST /manuals · GET /categories</td><td>Manuals and categories (upload indexes the PDF)</td></tr>
<tr><td>/history · /memory · GET /profile</td><td>Per-user history, saved appliances; what a personal key holds</td></tr>
</tbody></table>
<h3>Settings (environment variables, src/homefix/config.py)</h3>
<table class="small"><thead><tr><th>Variable</th><th>Default</th><th>Meaning</th></tr></thead><tbody>
<tr><td>MANUALS_COLLECTION / FORUM_COLLECTION</td><td>manuals_v2 / forum_v2</td><td>Qdrant collections</td></tr>
<tr><td>TEXT_EMBEDDER · TEXT_DIM</td><td>bge-small · 384</td><td>meaning vectors (hashing = offline tests)</td></tr>
<tr><td>SPARSE_ENCODER · RERANKER</td><td>bm25 · cross-encoder</td><td>keyword vectors · relevance model</td></tr>
<tr><td>CHUNK_TOKENS · CHUNK_OVERLAP_TOKENS</td><td>200 · 30</td><td>chunk size and overlap</td></tr>
<tr><td>CONTEXT_TOKENS</td><td>600</td><td>evidence budget sent to the LLM</td></tr>
<tr><td>IKEA_MARKET</td><td>de/en</td><td>ikea.com country/language</td></tr>
</tbody></table>
<h3>Files</h3>
<table class="small"><tbody>
<tr><td>src/homefix/rag/</td><td>query.py, search.py, rerank.py, context.py, answer.py: the stages; cache.py: the answer cache</td></tr>
<tr><td>src/homefix/ingestion/</td><td>pdf_renderer.py, chunker.py, embedders.py, pipeline.py: indexing</td></tr>
<tr><td>src/homefix/</td><td>api.py, events.py, ikea.py, suggest.py, vision.py, memory.py, tokens.py, config.py</td></tr>
<tr><td>n8n/workflows/</td><td>04-diagnose-rag.json, 05-assembly-identify.json (02 = older agent version)</td></tr>
<tr><td>frontend/src/</td><td>App.tsx, components/ (ArchitecturePage, AssemblyView, ProblemForm, …), api/</td></tr>
<tr><td>scripts/</td><td>ingest_catalog.py, reindex.py, eval_rag.py, eval_photos.py, check_workflows.py, …</td></tr>
<tr><td>homefix.sh</td><td>start / status / share / restart / stop / logs / workflows</td></tr>
<tr><td>requirements.lock</td><td>exact Python versions 1.0 was tested with; Docker images pinned in docker-compose.yml</td></tr>
<tr><td>docs/</td><td>RAG_PIPELINE.md, EVAL_RESULTS.md, CHANGELOG.md, this guide</td></tr>
</tbody></table>
<h3>Glossary</h3>
<dl class="gloss">
<dt>BM25</dt><dd>Keyword relevance: rare words count more, repeated words saturate.</dd>
<dt>Dense vector / embedding</dt><dd>A list of numbers capturing meaning; similar texts are close.</dd>
<dt>RRF</dt><dd>Reciprocal Rank Fusion: combine rankings by Σ 1/(60 + rank); needs no score calibration.</dd>
<dt>Cross-encoder</dt><dd>A model that reads question and passage together and outputs relevance.</dd>
<dt>CLIP</dt><dd>A model that puts images and text into one vector space; used to match photos with pages.</dd>
<dt>Grounding</dt><dd>Checking that each statement is supported by a retrieved source.</dd>
<dt>SSE</dt><dd>Server-Sent Events: a one-way live stream from server to browser.</dd>
<dt>Tunnel</dt><dd>An outbound connection from your laptop to Cloudflare that makes a local port reachable at a public URL.</dd>
</dl>
</section>""")

DOC = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>HomeFix — Build, Run, Teach</title>
<style>{CSS}</style></head><body>{''.join(S)}</body></html>"""
out = HERE / "HomeFix_Guide.html"
out.write_text(DOC)
print("wrote", out, f"{len(DOC) / 1e6:.1f} MB")
