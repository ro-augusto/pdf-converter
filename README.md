# PDF Converter

Built for a finance team that needed to convert batches of receipts without uploading documents to a third-party service. The converter is self-hosted and accepts up to 100 images and office documents per batch. It returns a ZIP with the PDFs and a JSON report.

We tested the deployed tool with a real batch of 62 files. If two inputs produce the same filename, the converter numbers the outputs. A failed conversion goes in the report without discarding the rest of the batch.

## Example batch

Two sample files named `receipt.png` and one invalid image produce `receipt.pdf`, `receipt (2).pdf`, and `relatorio.json`. The report records two successful conversions and one failure.

## Run locally

Requires Docker and Docker Compose.

```sh
cp .env.example .env
openssl rand -hex 32
```

Put the generated value in `CONVERTER_API_KEY` in `.env`, then start the app:

```sh
docker compose -f compose.yaml -f compose.demo.yaml up --build
```

Open <http://localhost:8080>. The demo has no user login; run it on your own machine and use sample files.

## How it works

FastAPI queues each upload and sends individual files to a process pool. Pillow handles images, LibreOffice handles office files, and PyMuPDF checks that every output page renders. Nginx serves the interface and adds the API key when forwarding requests; the browser never sees the key.

Each upload is limited to 25 MiB per file and 500 MiB in total. Finished batches remain available for about a day. A restart interrupts jobs in progress.

## Tests

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
```

The suite generates its own inputs and checks naming collisions, image conversion and the API batch flow. It doesn't check Office formatting.

## Before deploying

Put the service behind HTTPS and authentication. The backend uses one shared key and does not isolate users' batches. The local demo config isn't meant for a public server.

PyMuPDF is available under [AGPLv3 or a commercial license](https://pymupdf.io/licensing). No project license has been selected.
