# Taste Profile

Taste Profile helps me find an idea I saved in an Instagram Reel after I’ve forgotten the caption or creator. I built a Python pipeline that extracts useful details, assigns topics, and writes linked Obsidian notes. The Next.js app lets me find those ideas again through search and an interactive topic graph.

[Open the live demo](https://taste-profile-portfolio.vercel.app/). The read-only demo uses a fixed sample of nine real Reels from my saved collection. It includes 49 keyframes, stored classifications and extracted text, and links to the original Instagram posts. This repository contains the app and the same sample used in production.

## Run the live demo locally

With Node.js 20 or newer:

```sh
cd web
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000). Try searching for “Hario V60,” opening a Reel’s keyframe filmstrip, or following its topics in the graph. The app reads its checked-in snapshot and needs no database, API keys, or model calls. See the [web app README](web/README.md) for production build and deployment settings.

## Try the Python workflow

With Python 3.10 or newer, run these from the repository root:

```sh
python build_sample_vault.py demo-vault
python -m ingest fixtures/local-caption.json --vault-dir vault --work-dir work
```

Open `demo-vault` in Obsidian and start with its dashboard or graph. The sample builder requires a new or empty output directory. The ingestion command accepts a local manifest, image, video, or directory of images and starts offline. See the [example configuration](.env.example) and [optional dependencies](requirements.txt) for other processing options.

The regression suite uses the Anthropic SDK for mocked classification and OCR tests. It needs no API key or provider requests.

```sh
python -m pip install 'anthropic>=0.40.0'
python -m unittest discover -s tests
```

The [architecture notes](docs/architecture.md) describe how the local workflow and web app fit together. The [provenance notes](docs/provenance.md) describe the sources and publication scope. The separate [fictional showcase](showcase/README.md) is available as an offline example.

## License

The [MIT License](LICENSE) applies to Zenji Van Zutphen’s source code and its accompanying technical documentation. The Reel snapshot, creator captions, transcripts, keyframes, standalone portfolio prose, screenshots, and fictional sample records are outside this grant. The source links identify the original posts. The fonts and third-party dependencies retain their own licenses.
