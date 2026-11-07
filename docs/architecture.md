# Architecture

The local CLI reads a manifest, image, video, or directory of images and passes it to a staged Python pipeline. A manifest has a stable ID and can provide a caption, an optional reference URL, and optional media. The ID also names intermediate outputs so repeated processing can reuse work.

| Stage | Role |
| --- | --- |
| Local source | Reads a file or manifest and resolves relative media paths. |
| Audio and keyframes | Extracts useful signals from the media. Transcription and OCR are optional. |
| Classifier and taxonomy | Proposes topic labels and resolves them to a consistent vocabulary. Corrections and aliases can be supplied locally. |
| Obsidian writer | Writes notes, field provenance, topic links, and a dashboard. It can copy images into the vault as attachments. |

The [static portfolio demo](../showcase/README.md) uses a separate fictional manifest to build a case study, search, an interactive topic graph, and individual detail pages. The graph adapts the original Canvas renderer. Search and graph interactions run in the browser.

The [Next.js graph reference](../web/README.md) is a small static shell around the original renderer. It shares a six-record fictional fixture with the sample Obsidian builder. It has no API handlers or database client.

The private application uses a Supabase queue and a Python worker for media processing, plus a Next.js interface for browsing. It also lets an operator record corrections separately from the classifier output. The connected ingestion adapters, queue schema, database, storage, and operator routes are outside this release.
