"""Runs the spec grabber in Python instead of through the Confluence user macro.

Before: the pipeline wrote a ``sharext_spec-scraper`` macro onto a scratch wiki page
(or used the one already on the product's load page), fetched that page's rendered
view, and read the CSV out of the ``<pre>`` block plus the "Scrape Errors" rows.

Now: the pipeline reads the macro's *settings* from the load page's storage format
(the macro XML stays in the page even after the user macro is uninstalled), or falls
back to the space/title mapping below, then walks the page tree over the REST API
with :class:`SpecScraper`. Nothing is written to the wiki.
"""
import html
from collections import namedtuple

from bs4 import BeautifulSoup

from utilities import logger
from wiki_tools.scraper import SpecScraper
from wiki_tools.storage import macro_bodies, macro_params

SPEC_GRABBER_MACRO = "sharext_spec-scraper"

# ``result`` is the full ScrapeResult (pages, bodies, rows), used by the load-time QC.
SpecGrabberOutput = namedtuple("SpecGrabberOutput", ["csv", "errors", "result"], defaults=(None,))
SpecGrabberSettings = namedtuple("SpecGrabberSettings", ["space", "title", "destination", "bonus"])


def _version_number(version: str) -> float:
    version = version.replace("-", ".")
    version_values = [int(x, 10) for x in version.split(".")]
    version_number = 0.0
    for i, value in enumerate(version_values):
        version_number = version_number + (value / (10.0 ** i))
    return version_number


def spec_grabber_targets(product_type: str, version: str) -> (str, str):
    """Fallback (space key, root page title) when the config gives no variables page.

    Moved unchanged from ``WikiClient._get_spec_grabber_targets``.
    """
    version_number = _version_number(version)
    target_mapping = {
        "sdtm": ("SDTM" + str(version).replace("-", "DOT").replace(".", "DOT"), "SDTM tables"),
        "sendig": ("SENDIG", "SENDIG domain tables"),
        "adamig": (product_type.upper() + str(version).replace("-", "DOT").replace(".", "DOT"), "ADaMIG tables"),
        "cdash": ("CMIG" + str(version_number + 1).replace("-", "DOT").replace(".", "DOT"), "The CDASH Model"),
        "cdashig": ("CMIG" + str(version).replace("-", "DOT").replace(".", "DOT"), "CDASHIG Metadata Tables"),
    }
    default_space_name = product_type.upper() + str(version).replace("-", "DOT").replace(".", "DOT")
    default_tables_name = product_type.upper() + " tables"
    return target_mapping.get(product_type, (default_space_name, default_tables_name))


def _parse_page_param(value: str, default_space: str) -> (str, str):
    """The macro's ``page`` parameter: an ``<ac:link><ri:page .../></ac:link>`` or ``SPACE:Title``."""
    soup = BeautifulSoup(value or "", "html.parser")
    ri_page = soup.find("ri:page")
    if ri_page is not None:
        return ri_page.get("ri:space-key") or default_space, ri_page.get("ri:content-title", "")
    text = soup.get_text().strip()
    if ":" in text:
        space, title = text.split(":", 1)
        return space.strip(), title.strip()
    return default_space, text


def find_spec_grabber_settings(body: str, default_space: str):
    """Settings of the first spec grabber macro in a storage-format body, or ``None``.

    The first one is used because the old code read the first ``<pre>`` on the page.
    """
    macros = macro_bodies(body or "", SPEC_GRABBER_MACRO)
    if not macros:
        return None
    params = macro_params(macros[0])
    space, title = _parse_page_param(params.get("page", ""), default_space)
    if not title:
        return None
    destination = BeautifulSoup(params.get("for", ""), "html.parser").get_text().strip() or None
    bonus = BeautifulSoup(params.get("bonus", ""), "html.parser").get_text().strip() or None
    return SpecGrabberSettings(space, title, destination, bonus)


def run_spec_grabber(source, wiki_base_url: str, document_id: str = None,
                     product_type: str = None, version: str = None) -> SpecGrabberOutput:
    """Scrape the specification tables for one product.

    ``source`` is anything with ``get_page``/``find_page``/``children``/``parent``
    (the REST client in production, ``InMemoryConfluence`` in tests).
    ``document_id`` is the config's ``variables`` page; when it is missing, or the page
    has no spec grabber macro, the root page comes from :func:`spec_grabber_targets`.
    """
    settings = None
    if document_id:
        load_page = source.get_page(str(document_id))
        settings = find_spec_grabber_settings(load_page.body, load_page.space_key)
        if settings is None:
            logger.info(f"No {SPEC_GRABBER_MACRO} macro on page {document_id}; using the default spec grabber target")
    if settings is None:
        if not product_type or not version:
            raise ValueError("Spec grabber needs a variables page with a spec grabber macro, or a product type and version")
        space, title = spec_grabber_targets(product_type, version)
        settings = SpecGrabberSettings(space, title, "Library", None)

    root = source.find_page(settings.space, settings.title)
    if root is None:
        raise Exception(f"Spec grabber root page not found: {settings.space}:{settings.title}")
    logger.info(f"Running spec grabber on {settings.space}:{settings.title} (for={settings.destination})")
    result = SpecScraper(source, wiki_base_url).scrape(root, settings.destination, settings.bonus)
    # The old path read the CSV as text out of rendered HTML, which decoded every entity.
    # to_csv() copies the macro's quoting (only values containing a comma), so a cell like
    # "CLOUDY" was written unquoted and csv.DictReader took its quotes as CSV quoting.
    return SpecGrabberOutput(html.unescape(result.to_csv_rfc4180()), list(result.scrape_errors), result)
