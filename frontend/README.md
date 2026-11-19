# HomeFix frontend (Vite + React + TypeScript)

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173  (mock data, no backend needed)
npm run build      # type-check + production build
```

## Map of the code
```
src/
  main.tsx            entry: mounts <App/>
  App.tsx             owns the state, wires everything together
  api/types.ts        THE contract with the backend (read this first)
  api/mock.ts         canned response so the UI works without a backend
  api/client.ts       the only place that talks to the backend (mock <-> real switch)
  components/         ManualList, ProblemForm, PipelineSteps, DiagnosisCard, EvidencePanel
  styles.css          design tokens (light + dark) and layout
```

## Learning path (React + TS in ~2 hours)
1. **Props & components** – open `DiagnosisCard.tsx`. A component is a function that returns UI from its inputs (props). Change the confidence text and watch the page update.
2. **State** – `App.tsx` uses `useState`. Why is `selected` in App and not in ManualList? (Because the Diagnose button, in another component, needs it. "Lift state up".)
3. **Effects** – `useEffect(() => {...}, [])` in App loads manuals once; `ProblemForm` uses an effect with *cleanup* to free the image preview URL.
4. **Types** – break `types.ts` (rename a field), run `npm run build`, read the errors. This is how TypeScript protects the frontend/backend agreement.
5. **Async** – `run()` in App: `await`, `try/catch/finally`, and why `running` is reset in `finally`.

## Starter tasks for teammates (each = one branch + merge request)
- [ ] Real PDF upload in `ManualList` (`POST /manuals`), progress + error states
- [ ] Show the page image for a `ManualEvidence` (`page_image_url`) in a modal
- [ ] Clickable citations: clicking "Manual p.31" scrolls to / highlights that evidence card
- [ ] Forum cards link to `url` (open in new tab, `rel="noopener noreferrer"`)
- [ ] Mobile polish: test at 375px wide, make the camera button big
- [ ] "How it works" tab from the prototype (`prototype/index.html`)
