# The HomeFix guide (PDF)

`docs/HomeFix_Guide.pdf` is generated from these files, so it can be rebuilt after the code changes:
code excerpts are read from the source files and the n8n diagrams are drawn from `n8n/workflows/*.json`.

```bash
pip install pygments                                   # once (code highlighting)
(cd docs/guide && npm install --no-save puppeteer-core@23)   # once (drives Google Chrome; git-ignored)
# with the app running (guide chapter 8):
node docs/guide/screenshots.mjs docs/guide/img <photo.jpg>   # screenshots (fresh browser profile)
python docs/guide/build_guide.py                       # -> docs/guide/HomeFix_Guide.html
node docs/guide/print_pdf.mjs "$PWD/docs/guide/HomeFix_Guide.html" "$PWD/docs/HomeFix_Guide.pdf"
```
The screenshot script saves three IKEA products to its own (throwaway) browser profile; remove them afterwards
with the Remove buttons or by deleting that user's rows from `data/homefix.db`.
