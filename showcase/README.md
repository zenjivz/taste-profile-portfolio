# Taste Profile fictional showcase

This separate offline example includes search, an interactive topic graph, and a detail page for each of 18 fictional Reels across six topics. Every record in `data/showcase.json` was written for the showcase. The dataset has no live Instagram links, captions, transcripts, media, account identifiers, or personal notes.

## Build and open locally

Use Node.js 20 or newer. The build needs no package installation or external service.

```sh
npm run check
npm run build
```

Open `dist/index.html` in a browser. The build outputs static files in `dist/` and validates the synthetic manifest, the generated routes, and internal links. To preview over HTTP, run `python -m http.server 8317 --bind 127.0.0.1 --directory dist` and open `http://127.0.0.1:8317/`. Stop the preview server with Ctrl+C.

## Relationship to the personal app

The showcase adapts the original Taste Profile Canvas force simulation, rendering, and gestures. The [live Next.js demo](../web/README.md) includes the original renderer at [`web/app/graph/canvas.tsx`](../web/app/graph/canvas.tsx). The showcase's paper palette, graph controls, and Reel detail layout also draw from the original interface.

The original Next.js app reads from Supabase. The showcase generates every page from fields validated at build time. It projects the fields needed for each page into its HTML and keeps the raw manifest in source. Search ranks title, topic, and summary matches in the browser. Related items share assigned topics. The graph links to internal sample detail pages and supports a text list of topics as an alternative to the Canvas.

The showcase has no accounts, backend, write routes, data ingestion, model calls, or external assets. All pages can be opened without signing in. The [live demo](../web/README.md) uses a separate nine-Reel snapshot.
