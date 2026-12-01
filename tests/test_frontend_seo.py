import json
from pathlib import Path
import shutil
import subprocess
import unittest
from urllib.parse import urlsplit
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js is required to exercise frontend route metadata")
class TestFrontendSEO(unittest.TestCase):
    def get_meta(self, paths):
        result = subprocess.run(
            [
                NODE, "--input-type=module", "-e",
                "import { getPageMeta } from './src/seo/pageMeta.js';"
                "const paths = JSON.parse(process.argv[1]);"
                "console.log(JSON.stringify(paths.map(getPageMeta)));",
                json.dumps(paths),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(result.stdout)

    def test_account_and_pricing_routes_have_specific_metadata_but_stay_noindex(self):
        paths = ["/login", "/signup", "/payment/success", "/pricing", "/ovd-admin"]
        titles = ["Sign In", "Create Account", "Payment Successful", "Plans & Pricing", "OVD Admin"]
        for path, title, meta in zip(paths, titles, self.get_meta(paths)):
            with self.subTest(path=path):
                self.assertTrue(meta["title"].startswith(title))
                self.assertTrue(meta["description"])
                self.assertTrue(meta["noindex"])
                self.assertEqual(meta["canonical"], f"https://ovd.winplaybox.in{path}")

    def test_dashboard_routes_have_private_page_titles(self):
        paths = ["/dashboard", "/dashboard/billing", "/ovd-admin/billing/voices"]
        for path, title, meta in zip(paths, ["Creator Dashboard", "Billing", "Voices"], self.get_meta(paths)):
            self.assertEqual(meta["title"], f"{title} | OVD")
            self.assertTrue(meta["noindex"])
            self.assertEqual(meta["canonical"], f"https://ovd.winplaybox.in{path}")

    def test_downloader_alias_and_unknown_route_have_distinct_canonical_behavior(self):
        alias, canonical, missing = self.get_meta([
            "/TIKTOK-PHOTO-DOWNLOADER/", "/tiktok-video-downloader", "/missing",
        ])
        self.assertEqual(alias["canonical"], "https://ovd.winplaybox.in/tiktok-video-downloader")
        self.assertEqual(alias["title"], canonical["title"])
        self.assertTrue(missing["noindex"])
        self.assertNotIn("canonical", missing)

    def test_sitemap_only_lists_indexable_canonical_routes(self):
        sitemap = ElementTree.parse(ROOT / "public" / "sitemap.xml")
        urls = [loc.text for loc in sitemap.findall(".//{*}loc")]
        self.assertTrue(urls)
        for url, meta in zip(urls, self.get_meta([urlsplit(url).path for url in urls])):
            with self.subTest(url=url):
                self.assertFalse(meta.get("noindex"))
                self.assertEqual(meta["canonical"], url)
                self.assertTrue(meta["title"])
                self.assertTrue(meta["description"])
