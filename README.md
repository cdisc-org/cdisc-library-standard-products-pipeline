# CDISC Standards Pipeline

Generates CDISC Library JSON from the wiki for SDTM, SDTMIG, SEND, ADaM, ADaMIG, CDASH and CDASHIG.

The repo also contains `wiki_tools/`, which replaces the Confluence user macros (cdisc-org/confluence-macros) with Python scripts that use the Confluence REST API.

## Setup

Requires Python 3.12.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Set these as environment variables, in a `.env` file in the repo folder, or on the command line:

* `CONFLUENCE_USERNAME`
* `CONFLUENCE_PASSWORD`
* `LIBRARY_API_KEY`

## Running the pipeline

The pipeline needs the wiki page ID for each metadata table. Get a page's ID from the `...` menu on the page > Page Information; it's the `pageId=` in the URL.

Put the IDs in a config file (see `configs/` for examples):

```
{
    "summary": "11111111",
    "classMetadata": "11111111",
    "domainsMetadata": "11111111",
    "datasetMetadata": "11111111",
    "datastructures": "11111111",
    "variableSets": "11111111",
    "variables": "11111111",
    "scenarioMetadata": "11111111"
}
```

Only include the keys the product uses. For example, SDTM products only need classes, datasets and variables. You can also set each one as an environment variable with the same name.

Then run:

```
python .\parse_document.py -c .\configs\sdtmig-3-4.json -o sdtmig-3-4.json
```

Options:

* `-c, --config` - config file
* `-u, --username`, `-p, --password` - Confluence login (default: `CONFLUENCE_USERNAME` / `CONFLUENCE_PASSWORD`)
* `-a, --api_key` - Library API key (default: `LIBRARY_API_KEY`)
* `-o, --output` - output file
* `-od, --output_directory` - output folder
* `-r, --report_file` - log file (default: `report.txt`)
* `-l, --log_level` - `info`, `debug` or `error` (default: `info`)
* `-i, --ignore_errors` - keep going when the spec grabber or QC finds errors (they're still logged)
* `--qc_strict` - stop the run when QC finds problems (unless `-i` is also set)
* `--qc_report_dir` - where QC reports go (default: `qc-reports`)

### Variables (spec grabber)

Variables are read from the spec tables on the wiki by `utilities/spec_grabber.py`. If `variables` is in the config, the pipeline uses the spec grabber settings on that page. Otherwise it uses the default space and page title for the product (`spec_grabber_targets` in the same file).

Scrape errors, such as a page with more than one table, stop the run unless `-i` is set.

### QC

After reading the spec tables, the pipeline runs the metadata checks on them. Findings are logged and a report is written to `qc-reports/`. They don't stop the run unless `--qc_strict` is set.

The checker is picked from the product and version (`DEFAULT_CHECKERS` in `utilities/load_qc.py`). To use a different one, add `"qcChecker": "<name>"` to the config, or `"qcChecker": "none"` to skip QC. Run `python -m wiki_tools.cli list-checkers` to see the names.

### Codelists

Codelist links are matched against the latest CT package in Library. If a codelist isn't in it (for example, it was retired), older packages are checked and a warning is logged.

## Tests

```
pytest
```

## Informative content

To load informative content into the database, for example TIG v1-0, set:

* `CONFLUENCE_USERNAME`
* `CONFLUENCE_PASSWORD`
* `COSMOSDB_CONNECTION_STRING_DEV`
* `COSMOSDB_DATABASE_NAME_DEV`
* `COSMOSDB_IG_DOCS_TABLE_NAME_DEV`
* `AZURE_CONNECTION_STRING` - blob storage connection string
* `ENVIRONMENT` - `cdisclibrary` blob storage environment (`dev`, `qa`, `stage`, or empty for prod)

Then run:

```
python load_ig.py -t https://wiki.cdisc.org/display/TATOBA/Tobacco+Implementation+Guide+Home -s tig -v 1-0
```

## Wiki tools

`wiki_tools` uses the same `CONFLUENCE_USERNAME` and `CONFLUENCE_PASSWORD`. Set `CONFLUENCE_TOKEN` to use a personal access token instead, or `CONFLUENCE_URL` (or `--url`) to point at a different wiki.

Pages can be given as an ID (`66272578`) or as `"SPACE:Title"`.

### Spec scraper

Shows what the pipeline reads from a page tree.

```
python -m wiki_tools.cli scrape 66272578 --format csv --out sdtmig-3-4.csv
```

Formats: `csv`, `csv-std`, `xml`, `table`, `json`. `--raw page|string|array|map` shows the intermediate steps for debugging.

### QC

Runs the same checks as the pipeline, without loading anything. Useful while a standard is being written.

```
python -m wiki_tools.cli qc 66272578 --tree-walk
python -m wiki_tools.cli qc <page id> --checker shareqc_sdtmig34_ds --param Domain=AE --param Class=Events
```

* Each page is checked with the settings of the QC macro on it. Use `--checker` and `--param` for pages that don't have one.
* Results print to the console and are saved to `qc-reports/` as `.json` and `.md`. Use `--no-report` to skip the files.
* `--post-comment` adds the findings to the page as a comment.
* `--strict` exits with code 1 if anything fails.
* Findings on pages where the QC macro has Suppress Output turned on are listed separately and don't count as failures.

### Reports

```
python -m wiki_tools.cli report specheads <page id>
python -m wiki_tools.cli report doc-check <page id> --name "SDTMIG v3.4"
python -m wiki_tools.cli report excerpts <page id> --outline
```

### Removing the macros from pages

Before the user macros are uninstalled, pages that use them have to be "baked": each macro is replaced with the content it would have shown. QC macros are removed and the table inside is kept.

```
python -m wiki_tools.cli inventory <page id> --all
python -m wiki_tools.cli bake <page id> --tree-walk --out-dir bake-review
python -m wiki_tools.cli bake <page id> --tree-walk --write
```

`inventory --all` lists every macro under a page and marks the ones `wiki_tools` doesn't handle. Confluence's own macros (`jira`, `status`, `info`, `children` and so on) show up there too and can be ignored.

Without `--write`, `bake` only saves before/after copies to `--out-dir`. With `--write` it updates the pages; the old versions stay in page history.

Once a page is baked, `qc` can't read the macro's settings anymore, so use `--checker` and `--param`.

Bake every page that `load_ig.py` reads before the macros are uninstalled.
