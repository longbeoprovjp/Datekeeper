# Contributing

Thanks for taking a look! Bug reports, ideas and pull requests are all welcome.

## Reporting bugs

Open an issue with:
- what you did, what you expected, and what happened instead;
- your browser and device (and the server's OS, if the problem is on the server side);
- for a scanning problem, the photo or barcode if you can share it. The **Text it read** section on the scan
  page is very useful too.

Security problems go through [SECURITY.md](SECURITY.md), not public issues.

## Development setup

```bash
git clone https://github.com/longbeoprovjp/Datekeeper.git datekeeper && cd datekeeper
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
DB_PATH=./data/dev.db .venv/bin/uvicorn app.main:app --reload --port 8000
```

For the optional scanning features, also install `requirements-ocr.txt` and run `scripts/get_models.py` (see
[docs/setup.md](docs/setup.md#2-optional-reading-dates-and-recognising-food)).

Where things are: [README → Project map](README.md#project-map), and the internals in
[docs/architecture.md](docs/architecture.md).

## Before you open a pull request

- `.venv/bin/python -m pytest` passes. Add a test for new behaviour; API tests are quick to write (see
  [tests/conftest.py](tests/conftest.py)).
- Keep it simple to run: no build step for the front end, no new required services. Heavy extras (like the
  OCR and recognition models) stay optional and are imported lazily.
- The UI has to work on a phone and in both light and dark themes. Use the colour tokens at the top of
  `index.html` rather than fixed colours.
- Error messages and labels are written for people who aren't programmers.

By contributing, you agree your work is released under the [MIT License](LICENSE).
