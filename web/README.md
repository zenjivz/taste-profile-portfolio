# Taste Profile live demo

This read-only Next.js app serves the same nine-Reel sample as the [public demo](https://taste-profile-portfolio.vercel.app/). It includes pipeline status, search, a digest, an interactive topic graph, extracted products and places, and Reel detail pages.

With Node.js 20 or newer, run these commands from `web/`:

```sh
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000). For a production build, run `npm run build` and then `npm start`.

For Vercel, use the Next.js framework preset, set the root directory to `web`, and use `.next` for the build output.

The app reads the fixed snapshot from `data/demo.json` and serves 49 keyframes from `public/demo-frames/`. No database, accounts, API credentials, or ingestion service is required. The font notices are in `public/fonts/`. See the [repository README](../README.md#license) for the scope of the code license.
