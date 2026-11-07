# Taste Profile

Taste Profile helps me find an idea I saved in a short video after I've forgotten the caption or creator. I built a searchable library and a topic graph so I can start from a remembered detail or browse from an interest.

This portfolio release includes the static demo and the local Python workflow. The demo has search, an interactive topic graph, and 18 fictional Reel pages across six topics. The Python workflow turns local media and captions into linked Obsidian notes. The original connected application and my saved Reel collection are private.

## Run the demo

[Open the live showcase](https://taste-profile-portfolio.vercel.app).

With Node.js 20 or newer:

```sh
cd showcase
npm run check
npm run build
```

Open `showcase/dist/index.html` from the repository root. The demo runs in the browser with no package installation, account, or external service. Try searching for “paper diffuser” or choosing Lighting in the topic graph.

Read the [case study](showcase/CASE_STUDY.md) for the design story and the [showcase README](showcase/README.md) for build and adaptation details.

## Try the local workflow

With Python 3.10 or newer, run these from the repository root:

```sh
python build_sample_vault.py demo-vault
python -m ingest fixtures/local-caption.json --vault-dir vault --work-dir work
```

Open `demo-vault` in Obsidian and start with its dashboard or graph. The sample builder requires a new or empty output directory. The ingestion command accepts a local manifest, image, video, or directory of images. It starts offline. See [the example configuration](.env.example) and [optional dependencies](requirements.txt) if you want to enable more processing.

The full regression suite needs the Anthropic SDK for mocked classification and OCR tests. It does not need an API key or make provider requests.

```sh
python -m pip install 'anthropic>=0.40.0'
python -m unittest discover -s tests
```

The [architecture notes](docs/architecture.md) cover the Python workflow, the static demo, and the separate Next.js graph reference in `web/`. The [provenance notes](docs/provenance.md) explain where the code and sample data came from.

## License

The [MIT License](LICENSE) applies to Zenji Van Zutphen's source code and its accompanying technical documentation. Standalone portfolio prose, screenshots, and fictional sample records are outside this grant. Third-party dependencies keep their own licenses. The real Instagram collection and its captions, transcripts, and media are excluded from this release, and the license grants no rights to Instagram or any third-party content.
