import requests
import json
from utilities import logger
from bs4 import BeautifulSoup
from utilities.spec_grabber import run_spec_grabber, SpecGrabberOutput
from wiki_tools.confluence import Confluence

class WikiClient:
    
    def __init__(self, token: str, spec_doc_id: str = None):
        self.token = token
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}"})
        self.spec_doc_id = spec_doc_id
        self.wiki_base_url = "https://wiki.cdisc.org"
        self.content_api_base_url = f"{self.wiki_base_url}/rest/api/content/"
        self.macros = {
            "summary": "35f2235a-e526-4b40-ad26-8161cd9defd7"
        }
        self._confluence: Confluence | None = None

    def get_wiki_json(self, document_id, doc_format = "view", path = ""):
        return self.get_json(self.content_api_base_url+f"{document_id}{path}?expand=body.{doc_format}")

    def get_page_labels(self, document_id):
        return self.get_json(self.content_api_base_url+f"{document_id}/label")

    def get_page_id(self, url):
        html = self.get_html(url)
        parser = BeautifulSoup(html, 'html.parser')
        data = parser.find("meta", {"name": "ajs-page-id"})
        return data.get("content")

    def get_html(self, url):
        raw_data = self.session.get(url)
        if raw_data.status_code == 200:
            return raw_data.text
        else:
            raise Exception(f"Get request to {url} returned unsuccessful response {raw_data.status_code}")
    
    def get_json(self, url):
        raw_data = self.session.get(url)
        if raw_data.status_code == 200:
            if not raw_data.encoding:
                raw_data.encoding = 'UTF-8'
            json_data = json.loads(raw_data.text)
            next = json_data["_links"].get("next")
            if next:
                base = json_data["_links"].get("base")
                json_data["results"].extend(self.get_json(f"{base}{next}")["results"])
            return json_data
        else:
            raise Exception(f"Get request to {url} returned unsuccessful response {raw_data.status_code}")
    
    def put_json(self, url, data):
        raw_data = self.session.put(url, data, headers={"Content-Type": "application/json"})
        if raw_data.status_code != 200:
            raise Exception(f"Put request to {url} returned unsuccessful response {raw_data.status_code}")
        
    def get_wiki_table(self, document_id, table_name):
        base_url = f"{self.wiki_base_url}/ajax/confiforms/rest/filter.action?pageId={document_id}&f={table_name}&q="
        response = self.session.get(base_url)
        if response.status_code != 200:
            raise Exception(f"Invalid url for wiki document {document_id} and table {table_name}")
        return json.loads(response.text)
    
    def get_confluence(self) -> Confluence:
        """REST client for the spec grabber, using this client's token."""
        if self._confluence is None:
            self._confluence = Confluence(self.wiki_base_url, token=self.token)
        return self._confluence

    def run_spec_grabber(self, document_id, product_type, version) -> SpecGrabberOutput:
        """Scrape the spec tables for a product (replaces update_spec_grabber_content + get_wiki_json)."""
        return run_spec_grabber(self.get_confluence(), self.wiki_base_url, document_id, product_type, version)

    def download_file(self, file_path):
        url = f"{self.wiki_base_url}{file_path}"
        raw_data = self.session.get(url)
        if raw_data.status_code == 200:
            return raw_data.content
        else:
            raise Exception(f"Get request to {url} returned unsuccessful response {raw_data.status_code}")
