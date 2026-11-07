# Next.js graph reference

This small static preview pairs the original Taste Profile graph renderer with the six-record fictional fixture used by the sample Obsidian vault. The [portfolio demo](../showcase/README.md) has the case study, search, and the larger fictional collection.

Use Node.js 20 or newer. From this directory:

```sh
npm ci
npm run typecheck
npm run build
```

The static export is written to `out/`. For development, run `npm run dev` and open `http://localhost:3000`.
