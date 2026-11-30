"""Confluence access layer.

Replaces everything the Velocity macros got from the Confluence runtime:
``$content``, ``$pageManager.getPage(space, title)``, ``$page.SortedChildren``,
``$page.Descendants``, ``$page.BodyAsString``, ``$page.UrlPath``.

Two implementations share one interface:

* :class:`Confluence` talks to Confluence Data Center/Server over REST
  (user macros only exist on DC/Server, so that is what wiki.cdisc.org runs).
* :class:`InMemoryConfluence` holds a page tree in memory, for tests and for
  running the ports against exported storage-format files offline.
"""
from __future__ import annotations

import json
import os
import pathlib
from dataclasses import dataclass, field
from typing import Iterator, Protocol

import requests


@dataclass
class Page:
    """The subset of Confluence's Page object the macros used."""

    id: str
    title: str
    space_key: str
    body: str = ""  # storage format (what $page.BodyAsString returned)
    parent_id: str | None = None
    version: int = 1
    url_path: str = ""

    @property
    def display_title(self) -> str:  # $page.getDisplayTitle()
        return self.title


class PageSource(Protocol):
    def get_page(self, page_id: str) -> Page: ...
    def find_page(self, space_key: str, title: str) -> Page | None: ...
    def children(self, page: Page) -> list[Page]: ...
    def parent(self, page: Page) -> Page | None: ...


# ---------------------------------------------------------------- tree helpers
# These are the Velocity #getKids / Descendants walks, written once.

def walk(src: PageSource, page: Page, depth: int = 1) -> Iterator[tuple[Page, int]]:
    """Depth-first, children in sort order, yielding (page, depth).

    Matches the macros' recursive ``#getKids`` (pre-order traversal of
    ``SortedChildren``), which is the order the spec scraper, childcontent and
    pagenav all relied on.
    """
    for kid in src.children(page):
        yield kid, depth
        yield from walk(src, kid, depth + 1)


def descendants(src: PageSource, page: Page) -> list[Page]:
    return [p for p, _ in walk(src, page)]


def ancestors(src: PageSource, page: Page) -> list[Page]:
    """Nearest parent first."""
    out, cur = [], src.parent(page)
    while cur is not None:
        out.append(cur)
        cur = src.parent(cur)
    return out


def resolve_page_param(src: PageSource, value: str, default_space: str) -> Page | None:
    """Resolve a macro ``page`` parameter of the form ``SPACE:Title`` or ``Title``."""
    if not value:
        return None
    if ":" in value:
        space, title = value.split(":", 1)
    else:
        space, title = default_space, value
    return src.find_page(space, title)


# ---------------------------------------------------------------- REST client

class Confluence:
    """Minimal Confluence Data Center REST client.

    Login, first match wins:

    1. a session passed in (the pipeline passes one with its own login);
    2. a personal access token: the ``token`` argument or ``CONFLUENCE_TOKEN``;
    3. username and password: ``CONFLUENCE_USERNAME`` and ``CONFLUENCE_PASSWORD``,
       the same variables the pipeline uses.

    The base URL is ``base_url``, else ``CONFLUENCE_URL``, else ``https://wiki.cdisc.org``.
    """

    DEFAULT_URL = "https://wiki.cdisc.org"

    def __init__(self, base_url: str | None = None, token: str | None = None,
                 session: requests.Session | None = None, timeout: float = 60):
        self.base = (base_url or os.environ.get("CONFLUENCE_URL") or self.DEFAULT_URL).rstrip("/")
        token = token or os.environ.get("CONFLUENCE_TOKEN")
        self.s = session or requests.Session()
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"
        elif session is None:
            username = os.environ.get("CONFLUENCE_USERNAME")
            password = os.environ.get("CONFLUENCE_PASSWORD")
            if username and password:
                self.s.auth = (username, password)
        self.s.headers.setdefault("Accept", "application/json")
        self.timeout = timeout
        self._cache: dict[str, Page] = {}
        self._kids: dict[str, list[str]] = {}

    # -- low level
    def _get(self, path: str, **params) -> dict:
        r = self.s.get(f"{self.base}{path}", params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def _to_page(self, data: dict) -> Page:
        anc = data.get("ancestors") or []
        page = Page(
            id=str(data["id"]),
            title=data["title"],
            space_key=data.get("space", {}).get("key", ""),
            body=data.get("body", {}).get("storage", {}).get("value", ""),
            parent_id=str(anc[-1]["id"]) if anc else None,
            version=data.get("version", {}).get("number", 1),
            url_path=data.get("_links", {}).get("webui", ""),
        )
        self._cache[page.id] = page
        return page

    # -- PageSource
    def get_page(self, page_id: str) -> Page:
        if page_id in self._cache:
            return self._cache[page_id]
        return self._to_page(self._get(f"/rest/api/content/{page_id}",
                                       expand="body.storage,ancestors,space,version"))

    def find_page(self, space_key: str, title: str) -> Page | None:
        data = self._get("/rest/api/content", spaceKey=space_key, title=title,
                         expand="body.storage,ancestors,space,version")
        res = data.get("results") or []
        return self._to_page(res[0]) if res else None

    def children(self, page: Page) -> list[Page]:
        if page.id in self._kids:
            return [self._cache[i] for i in self._kids[page.id]]
        kids, start = [], 0
        while True:
            data = self._get(f"/rest/api/content/{page.id}/child/page", start=start, limit=100,
                             expand="body.storage,ancestors,space,version")
            batch = [self._to_page(d) for d in data.get("results", [])]
            kids.extend(batch)
            if data.get("size", 0) < 100:
                break
            start += 100
        self._kids[page.id] = [k.id for k in kids]
        return kids

    def parent(self, page: Page) -> Page | None:
        return self.get_page(page.parent_id) if page.parent_id else None

    # -- writes (used by `bake` and `qc --post-comment`)
    def update_body(self, page: Page, new_body: str, message: str = "") -> Page:
        payload = {
            "id": page.id, "type": "page", "title": page.title,
            "space": {"key": page.space_key},
            "version": {"number": page.version + 1, "message": message},
            "body": {"storage": {"value": new_body, "representation": "storage"}},
        }
        r = self.s.put(f"{self.base}/rest/api/content/{page.id}", json=payload, timeout=self.timeout)
        r.raise_for_status()
        self._cache.pop(page.id, None)
        return self._to_page(r.json())

    def add_comment(self, page: Page, storage_html: str) -> dict:
        payload = {
            "type": "comment", "container": {"id": page.id, "type": "page"},
            "body": {"storage": {"value": storage_html, "representation": "storage"}},
        }
        r = self.s.post(f"{self.base}/rest/api/content", json=payload, timeout=self.timeout)
        r.raise_for_status()
        return r.json()


# ---------------------------------------------------------------- offline source

@dataclass
class InMemoryConfluence:
    """A page tree held in memory. ``children`` preserves insertion order,
    which stands in for Confluence's sort order."""

    pages: dict[str, Page] = field(default_factory=dict)
    order: dict[str, list[str]] = field(default_factory=dict)

    def add(self, page: Page) -> Page:
        self.pages[page.id] = page
        if page.parent_id:
            self.order.setdefault(page.parent_id, []).append(page.id)
        if not page.url_path:
            page.url_path = f"/pages/viewpage.action?pageId={page.id}"
        return page

    def get_page(self, page_id: str) -> Page:
        return self.pages[page_id]

    def find_page(self, space_key: str, title: str) -> Page | None:
        return next((p for p in self.pages.values()
                     if p.space_key == space_key and p.title == title), None)

    def children(self, page: Page) -> list[Page]:
        return [self.pages[i] for i in self.order.get(page.id, [])]

    def parent(self, page: Page) -> Page | None:
        return self.pages.get(page.parent_id) if page.parent_id else None

    # Convenience: load a tree exported as JSON
    # [{"id","title","space_key","parent_id","body"}...] in sort order.
    @classmethod
    def from_json(cls, path: str | os.PathLike) -> "InMemoryConfluence":
        src = cls()
        for item in json.loads(pathlib.Path(path).read_text(encoding="utf-8")):
            src.add(Page(**item))
        return src

    def update_body(self, page: Page, new_body: str, message: str = "") -> Page:
        page.body, page.version = new_body, page.version + 1
        return page

    def add_comment(self, page: Page, storage_html: str) -> dict:
        page.__dict__.setdefault("_comments", []).append(storage_html)
        return {"id": f"c{len(page.__dict__['_comments'])}"}
