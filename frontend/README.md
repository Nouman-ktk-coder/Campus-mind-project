# DocuMind - frontend

React 19 + Vite + TypeScript. Talks to the Express API in the project root.

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173  (backend must run on :3000 - npm run dev in the root)
```

`/api/*` requests are proxied to `http://localhost:3000` by Vite (see `vite.config.ts`), so no CORS setup is needed.

```
src/
  api/          fetch wrapper (ApiError), response types, DocuMind API calls
  components/   HealthBadge, Notice
  pages/        DocumentsPage (upload + library), ChatPage (Q&A with sources)
  styles.css    light + dark theme
```

Pages that call endpoints that don't exist yet show which step adds them.
