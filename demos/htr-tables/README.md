# HTR Tables Demo Generator

Isolated Python environment (`uv`) that installs `korv9/htr-tables` as an external dependency, runs consumer tests, and generates the static assets read by `frontend/src/projects/htr-tables/`.

## Usage

```sh
cd demos/htr-tables
python -m uv run pytest -v test_library.py
python -m uv run python generate_demo.py
python -m uv run pytest -v test_demo.py
```

Outputs are written to `frontend/public/projects/htr-tables/` (CC BY Rotemansarkivet folio 7 + CC BY 4.0 Swedish DARE example figures; no restricted Finnish scans).
