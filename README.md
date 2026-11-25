# CDISC Standards Pipeline

Pipeline for generating CDISC Library JSON from the wiki for the following product types:

* SDTM
* SDTMIG
* SEND
* ADAM
* ADAMIG
* CDASH
* CDASHIG

The repository also holds the **wiki tools** (`wiki_tools/`): Python replacements for the CDISC Confluence user macros (cdisc-org/confluence-macros). They cover the spec scraper, the metadata checks (QC), the tree reports, the display macros, and a `bake` command that replaces macro instances on wiki pages with static content. The pipeline uses the spec scraper and the metadata checks while it builds the JSON.

#### Requirements

##### Creating a virtual environment

1. Install Python 3.12
2. Install virtualenv
   `pip install virtualenv`
3. Create a virtual env
   `python3 -m venv <desired_virtual_env_path>`
4. Activate virtual env
   `<path_to_virtual_env>\Scripts\activate`
5. Install requirements from `requirements.txt`
   `pip install -r requirements.txt`

The wiki tools use the same requirements (`requests`, `beautifulsoup4`); nothing extra needs installing.

#### Running the pipeline

##### Setup

The pipeline requires the location of the expected wiki content be defined in 1 of 2 ways.

ex: https://wiki.cdisc.org/display/~nhaydel/ADaM+OCCDS+1.1+Metadata
Page Information from the ... on the top-right of the page
https://wiki.cdisc.org/pages/viewinfo.action?pageId=118327784

1. Through a config file mapping expected metadata tables to a wiki document id (pageId=):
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
   Note: Some product types only require certain keys to appear in the config. For example SDTM based products only have classes, datasets, and variables so only those values would need to appear in the config when generating the json for that product type. Additionally, the variables specifier is optional (see [Spec grabber](#spec-grabber) below).
2. Environment variables defined for each expected metadata table with the value being the associated document id. The environment variable names should match those shown in the config above.

##### Spec grabber

Variables come from the spec grabber, which runs in Python (`utilities/spec_grabber.py`) instead of the `sharext_spec-scraper` Confluence user macro. It reads the specification tables over the Confluence REST API and writes nothing to the wiki.

* If `variables` is set in the config, the pipeline reads that page and uses the settings (`page`, `for`, `bonus`) of the first spec grabber macro on it.
* If `variables` is not set, or that page has no spec grabber macro, the root page comes from the default space and title for the product type (`spec_grabber_targets` in `utilities/spec_grabber.py`).
* Scrape errors (for example, a page with more than one specification table) are always reported. They stop the run unless `-i` is given.

To see exactly what the spec grabber returns for a page tree, run the `scrape` command from the [wiki tools](#wiki-tools).

##### Metadata checks (QC) during the load

After the spec grabber runs, the pipeline runs the metadata checks on the same specification pages, the checks the old `shareqc_*` / `clibqc_*` macros did. Findings are logged, and a report is written to `qc-reports/` (`qc-<root page id>-<timestamp>.json` and `.md`). By default they don't stop the run. With `--qc_strict` they stop it, unless `-i` is also given.

* **Which checker runs:** the default for the product and version (see `DEFAULT_CHECKERS` in `utilities/load_qc.py`), for example SDTMIG 3.4 uses `shareqc_sdtmig34_ds` and SDTMIG/SENDIG 4.0 use `clibqc_ssig40`. To choose another, add `"qcChecker": "<checker name>"` to the config. `"qcChecker": "none"` turns QC off for that product. Products with no checker (for example ADaMIG 1.3) are skipped with a note in the log.
* **Checker settings** (Domain, Class, Purpose, Topic): taken from the QC macro on the page while one is still there. Otherwise they are worked out from the page: the dataset name and observation class the spec grabber found for it.
* `python -m wiki_tools.cli list-checkers` lists the checker names.

##### Command

###### Arguments

* -c, --config: Specify path to config file
* -u, --username: Confluence username (Can also be stored in the environment variable CONFLUENCE_USERNAME)
* -p, --password: Confluence password (Can also be stored in the environment variable CONFLUENCE_PASSWORD)
* -a, --api_key: CDISC library api key (Can also be stored in the environment variable LIBRARY_API_KEY)
* -r, --report_file: File to log report output. Defaults to report.txt
* -l, --log_level: Log level for all reporting. Options: info, debug, error. Defaults to info
* -i, --ignore_errors: Boolean flag for determining whether or not spec grabber/wiki document errors (and QC findings, with --qc_strict) should stop pipeline execution. These errors will be reported either way.
* -o, --output: Specifies output file
* --qc_report_dir: Folder for the QC report files. Defaults to qc-reports
* --qc_strict: Boolean flag; when set, QC findings stop the run (unless -i is also given)

Once the config or environment variables are set up, the pipeline can be run using the following command:

`python .\parse_document.py -u '<confluence_username>' -p '<confluence_password>' -a '<api_key>' -l '<log_level>' -i`

ex: `python .\parse_document.py -c config -l 'info' -i -o log.txt`

##### Tests

Tests can be run by running the following command from the root directory of this repository:

`pytest`

#### Informative Content

To load informative content into the database, for example, for TIG v 1-0:

- Set the env variables (or use the defined command line arguments):

   - `CONFLUENCE_USERNAME`
   - `CONFLUENCE_PASSWORD`
   - `COSMOSDB_CONNECTION_STRING_DEV`
   - `COSMOSDB_DATABASE_NAME_DEV`
   - `COSMOSDB_IG_DOCS_TABLE_NAME_DEV`
   - `AZURE_CONNECTION_STRING` - blob storage connection string
   - `ENVIRONMENT` - `cdisclibrary` blob storage environment (`dev`, `qa`, `stage`, or <empty> for prod)

- run the command:

   `python load_ig.py -t https://wiki.cdisc.org/display/TATOBA/Tobacco+Implementation+Guide+Home -s tig -v 1-0`

`load_ig.py` reads the rendered pages, so any page that uses the old user macros must be baked (see [Baking pages](#baking-pages)) before the macros are uninstalled from the wiki.

#### Wiki tools

`wiki_tools/` replaces the CDISC Confluence user macros with Python and the Confluence REST API.

| Old macro | Replacement |
|---|---|
| `sharext_spec-scraper` | `scrape` command; used by the pipeline through `utilities/spec_grabber.py` |
| 19 metadata check macros (`shareqc_*`, `clibqc_*`) | `qc` command |
| `qc_specheads`, `pubs_document-checker`, `excerpt-summary` | `report` command |
| Display, CRF, dataset and navigation macros (`dataset2`, `definexmltable`, `crfbody`, `xformrenderer`, `childcontent`, `pagenav`, and so on) | Python render functions, applied to pages with `bake` |

##### Connecting

The wiki tools log in with a Confluence personal access token, not the username and password the pipeline uses. Set:

* `CONFLUENCE_URL`: `https://wiki.cdisc.org`
* `CONFLUENCE_TOKEN`: your personal access token (Profile > Settings > Personal Access Tokens)

or pass `--url` and `--token` on the command line.

Pages can be given as a page id (`123456789`) or as `SPACE:Title` (`"SDTMIG:SDTMIG v3.4"`).

##### Spec scraper

```
python -m wiki_tools.cli scrape 123456789 --for Library --format csv --out sdtmig34.csv
python -m wiki_tools.cli scrape "SDTMIG:SDTMIG v3.4" --format xml
python -m wiki_tools.cli scrape 123456789 --format json      # rows per page plus a summary
python -m wiki_tools.cli scrape 123456789 --raw page         # troubleshooting views: page | string | array | map
```

* `--for`: `Library` (default, the mode the pipeline uses), `SHARE v1`, or `""` for a plain scrape
* `--bonus`: extra scraper options, e.g. `"Link diving;!Sequencing"`
* `--format`: `csv` (matches the old macro output), `csv-std` (standard CSV quoting), `xml`, `table`, `json`

##### Metadata checks (QC)

The same checks the pipeline runs during the load can be run on their own, for example while a standard is being drafted. The QC checks replace the 19 metadata check macros (`shareqc_*` and `clibqc_*`). The macros ran every time a page was displayed and showed their findings in a box above the table. The Python checks run when the command is run (by hand, on a schedule, or from a GitHub Action) and save their findings to files.

```
python -m wiki_tools.cli qc 123456789                            # check the QC macros on one page
python -m wiki_tools.cli qc "SDTMIG:SDTMIG v3.4" --tree-walk      # and every page under it
python -m wiki_tools.cli qc 123456789 --checker shareqc_sdtmig34_ds --param Domain=AE --param Class=Events
python -m wiki_tools.cli qc 123456789 --tree-walk --post-comment  # also post findings as a page comment
python -m wiki_tools.cli qc-file clibqc_sdtm30 table.html --param Purpose=Events   # a table saved locally
python -m wiki_tools.cli list-checkers
```

* By default each check uses the QC macro on the page and that macro's settings (Domain, Class, Purpose and so on). `--checker` and `--param` check the page's first table without a macro.
* `--strict` exits with code 1 when any check fails, for use in CI.
* `--json` prints the full report to the console as JSON.

Every `qc` run prints its results and writes two files to `qc-reports/` (change the folder with `--report-dir`, or skip the files with `--no-report`):

* `qc-<root page id>-<timestamp>.json`: the run, pass/fail counts, and each page's checker, settings, findings, link and the page version that was checked
* `qc-<root page id>-<timestamp>.md`: the same findings written for people, grouped by page with links back to the wiki

When the command runs in GitHub Actions, the Markdown report is also added to the job summary. Upload `qc-reports/` with `actions/upload-artifact` to keep each run's files.

`qc-reports/` is in `.gitignore`.

##### Reports

```
python -m wiki_tools.cli report specheads 123456789        # groups child pages by table heading row
python -m wiki_tools.cli report specheads 123456789 --mark # also highlights non-breaking spaces and non-ASCII characters
python -m wiki_tools.cli report doc-check 123456789 --name "SDTMIG v3.4"   # problem links, anchors, junk HTML
python -m wiki_tools.cli report excerpts 123456789 --outline
```

Add `--out <file>` to write the report to a file, or `--html` for storage-format output.

##### Baking pages

Before the user macros are uninstalled, every page that uses them has to be converted to static content, or that content will disappear from the page. `bake` renders each macro instance in Python and replaces it in the page's storage format, innermost macros first.

```
python -m wiki_tools.cli inventory 123456789                               # which macros are used on which pages
python -m wiki_tools.cli bake 123456789 --tree-walk --out-dir bake-review  # dry run: before/after XML per page
python -m wiki_tools.cli bake 123456789 --tree-walk --write                # update the pages
```

* Always do a dry run first and review the before/after files in `--out-dir`.
* `--only` limits the bake to a comma-separated list of macro names.
* `--reports snapshot` (default) replaces report macros with their current output. `--reports remove` deletes them.
* QC macros are unwrapped: the table stays and the macro around it is removed. Once a page is baked, `qc` can no longer find the macro's settings, so use `--checker` and `--param`.
* Each `--write` creates a new page version, so a page can be restored from page history.

##### More detail

`wiki_tools/MIGRATION.md` maps every old macro to its replacement and lists the bugs found in the Velocity code and how each was handled. The QC checks fix the old macros' known quirks (checks that never ran, typos in finding text and others), so their findings don't match the old macros word for word.

##### Offline testing

Every command also works on a page tree saved as JSON, with no wiki connection:

```
python -m wiki_tools.cli --tree tree.json scrape 1 --format csv
```
