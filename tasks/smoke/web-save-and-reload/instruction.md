The local note editor shows “Saved” when you click Save, but the note is lost after reloading the page. Fix the persistence behavior in `/app/app.js`.

- Save must persist the current note in this browser. Reloading the page on the same origin must restore the exact saved text, including line breaks and Unicode characters.
- Editing without clicking Save must leave the previous saved text intact when the page is reloaded.
- A later save must replace the earlier saved text.

Keep the existing note field, Save button, status text, and server entry point. This is a local-only app. Run it with `node /app/server.cjs` and visit `http://127.0.0.1:4173`.
