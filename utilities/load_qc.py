"""Runs the metadata checks (QC) on the spec tables while the JSON is being built.

The spec grabber already fetches every specification page for a product. This
module runs the matching QC checker on those same pages, logs the findings, and
writes a report. By default problems are reported and the load carries on. With
``--qc_strict`` they stop the run, unless ``-i`` is also given.

Which checker runs:

1. ``qcChecker`` in the config (or the ``qcChecker`` environment variable), e.g.
   ``"shareqc_sdtmig34_ds"``. ``"none"`` turns QC off for that product.
2. Otherwise the default for the product type and version (``DEFAULT_CHECKERS``).
3. If neither matches, QC is skipped with a note in the log.

Checker settings (Domain, Class, Purpose, Topic, Ig) come from the QC macro on the
page while one is still there. Otherwise they are worked out from the page itself:
the dataset name and observation class the spec grabber found for it.
"""
import re
import sys

from utilities import constants, logger
from wiki_tools.qc import CHECKERS, find_checker_instances, run_checker
from wiki_tools.qc.engines import AdamQC, CdashIGQC, CdashModelQC, IGQC, ModelQC, parse_body
from wiki_tools.qc.report import build_report, write_report
from wiki_tools.storage import as_bool

# (pattern on "<product type>-<version>", checker). First match wins.
# Integrated (TIG) products are matched on "integrated/<product>-<subtype>-<version>".
DEFAULT_CHECKERS = [
    (r"sdtm-1-7", "shareqc_sdtm17_ds"),
    (r"sdtm-1-8", "shareqc_sdtm18_ds"),
    (r"sdtm-2-0", "shareqc_sdtm20_ds"),
    (r"sdtm-2-1", "shareqc_sdtm21_ds"),
    (r"sdtm-3-0", "clibqc_sdtm30"),
    (r"sdtmig-3-3", "shareqc_sdtmig33_ds"),
    (r"sdtmig-3-4", "shareqc_sdtmig34_ds"),
    (r"(sdtmig|sendig)-4-0", "clibqc_ssig40"),
    (r"sendig-3-1(-1)?", "shareqc_sendig31x_ds"),
    (r"sendig-ar-1-0", "shareqc_sendigar10_ds"),
    (r"sendig-dart-1-2", "shareqc_sendigdart12_ds"),
    (r"sendig-genetox-1-0", "shareqc_sendiggenetox10_ds"),
    (r"cdashig-.*", "shareqc_cdashig_ds"),
    (r"cdash-.*", "shareqc_cdashmodel_ds"),
    (r"adamig-1-2", "shareqc_adamig12_ds"),
    (r"integrated/tig-sdtm-1-0", "shareqc_sdtm4tig10_ds"),
    (r"integrated/tig-send-1-0", "shareqc_send4tig10_ds"),
    (r"integrated/tig-cdash-1-0", "shareqc_cdash4tig10_ds"),
]

SDTM_CLASSES = ("Events", "Findings", "Interventions")


def _config_value(config, key, default=None):
    """``Config.get`` raises on a missing or falsy value; this returns a default instead."""
    try:
        value = config.get(key)
    except KeyError:
        return default
    return value if value not in (None, "") else default


def select_checker(product_type, version, product_subtype=None, config=None):
    """The checker name for a product, or ``None`` when QC should be skipped."""
    configured = _config_value(config, constants.QC_CHECKER) if config is not None else None
    if configured:
        if str(configured).lower() == "none":
            return None
        if configured not in CHECKERS:
            raise ValueError(f"Unknown qcChecker {configured!r}. Known: {', '.join(sorted(CHECKERS))}")
        return configured
    key = f"{product_type}-{product_subtype}-{version}" if product_subtype else f"{product_type}-{version}"
    key = key.lower()
    for pattern, checker in DEFAULT_CHECKERS:
        if re.fullmatch(pattern, key):
            return checker
    return None


def _first_row(result, page):
    rows = result.tables.get(page.id) or []
    return rows[0] if rows else {}


def derive_params(checker, page, result, product_type):
    """Checker settings for a page that has no QC macro on it."""
    engine = CHECKERS[checker]
    row = _first_row(result, page)
    dataset = (row.get("Dataset Name") or "").strip()
    obs_class = (row.get("Observation Class") or "").strip()
    if isinstance(engine, IGQC):
        params = {"Domain": dataset, "Class": obs_class}
        if engine.p.ig_only == "param":
            params["Ig"] = "SEND" if "send" in (product_type or "").lower() else "SDTM"
        return params
    if isinstance(engine, ModelQC):
        # Class pages are checked against the class; dataset pages (DM, CO, TS...) against the dataset.
        purpose = obs_class if obs_class in SDTM_CLASSES else (dataset or obs_class)
        if not purpose:
            words = re.findall(r"[A-Za-z]+", page.title)
            purpose = words[0] if words else ""
        # v1.7/1.8 use a separate column set for the topic-variable table.
        topic_columns = engine.d["lists"].get("columnsTopic")
        table = parse_body(page.body)
        header = [h.strip() for h in table.header] if table else []
        topic = bool(topic_columns) and header == [h.strip() for h in topic_columns]
        return {"Purpose": purpose, "Topic": topic}
    if isinstance(engine, CdashIGQC):
        return {"Domain": dataset, "Class": obs_class} if engine.p.tig else {}
    if isinstance(engine, CdashModelQC):
        return {"Purpose": obs_class}
    if isinstance(engine, AdamQC):
        return {}
    return {}


def check_scraped_pages(checker, result, product_type):
    """QC results for every page the spec grabber took a table from: ``[(page, result)]``."""
    results = []
    for page in result.pages:
        instances = find_checker_instances(page.body)
        if instances:
            for name, params, body in instances:
                r = run_checker(name, body, **params)
                r.page_title = page.title
                r.suppressed = as_bool(params.get("Suppress", False))
                results.append((page, r))
            continue
        r = run_checker(checker, page.body, **derive_params(checker, page, result, product_type))
        r.page_title = page.title
        results.append((page, r))
    return results


def run_load_qc(product, scrape_result):
    """Run QC for a product during the load. Returns the report, or ``None`` when skipped."""
    config = product.config
    if scrape_result is None:
        return None
    checker = select_checker(product.product_type, product.version, product.product_subtype, config)
    if checker is None:
        logger.info(f"QC: no metadata checker for {product.product_type} {product.version}; skipping. "
                    "Set qcChecker in the config to choose one.")
        return None

    results = check_scraped_pages(checker, scrape_result, product.product_type)
    source = product.wiki_client.get_confluence() if hasattr(product.wiki_client, "get_confluence") else None
    report = build_report(source, scrape_result.root, results)
    summary = report["summary"]
    logger.info(f"QC ({checker}): {summary['checks']} checks, {summary['passed']} passed, "
                f"{summary['failed']} failed, {summary['suppressed']} suppressed, {summary['findings']} findings")
    for entry in report["results"]:
        if not entry["ok"] and entry["suppressed"]:
            logger.info(f"QC: {entry['page']} has {len(entry['findings'])} suppressed finding(s)")
        elif not entry["ok"]:
            logger.warning(f"QC: {entry['page']} has {len(entry['findings'])} finding(s)")
            for finding in entry["findings"]:
                logger.debug(f"QC: {entry['page']}: {finding}")

    report_dir = _config_value(config, constants.QC_REPORT_DIR)
    if report_dir:
        try:
            json_path, md_path = write_report(report, report_dir)
            logger.info(f"QC report written to {md_path} and {json_path}")
        except OSError as e:
            logger.warning(f"QC report could not be written to {report_dir}: {e}")

    if summary["failed"] and _config_value(config, constants.QC_STRICT, False):
        if _config_value(config, constants.IGNORE_ERRORS, False):
            logger.error("IGNORING QC FAILURES")
        else:
            logger.error("Metadata pipeline unable to proceed due to QC failures. Fix them, run without "
                         "--qc_strict, or use the -i (--ignore_errors) flag to ignore them.")
            sys.exit(1)
    return report
