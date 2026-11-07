# Provenance

The release is a clean source snapshot of parts of Zenji Van Zutphen's original Taste Profile project, with a local input adapter and a separate static portfolio demo. It carries no private Git history.

| Source | What was retained or adapted |
| --- | --- |
| `ingest/` and `vault_writer/` | Processing and note-writing stages from the original project. This release uses local input and local storage. Optional model adapters start disabled. |
| `web/app/graph/canvas.tsx`, `web/app/motion.tsx`, and `web/app/globals.css` | The original graph renderer, motion utilities, and styles, paired with a small static Next.js shell. |
| `showcase/` | A static demo whose Canvas layout, drawing, and gestures adapt the original graph. The palette, controls, and detail layout also draw from the original interface. |
| `fixtures/` and `showcase/data/` | Fictional records written for this release. The local workflow and Next.js graph reference share one fixture; the portfolio demo uses its own larger sample. The sample reference URLs use `example.invalid`. |
| `tests/` | Selected tests with synthetic or scrubbed inputs, plus coverage for the local workflow. |

The private collection, correction history, evaluation material, credentials, deployment details, and connected application code are outside this release. The demo includes no third-party Instagram content. Dependencies declared in the package files keep their respective licenses.
