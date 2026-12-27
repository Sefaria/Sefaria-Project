"""
sitemap.py - generate sitemaps of all available texts for search engines.

Outputs sitemaps and sitemapindex to the first entry of STATICFILES_DIRS by default, a custom directory can be supplied.
"""

import errno
import os
from datetime import datetime

from sefaria.constants.model import MIN_SOURCES_FOR_TOPIC_DISPLAY
from sefaria.model import *
from sefaria.system.database import db

from .settings import STATICFILES_DIRS


def chunks(l, n):
    """
    Yield successive n-sized chunks from l.
    """
    for i in range(0, len(l), n):
        yield l[i : i + n]


class SefariaSiteMapGenerator:
    hostnames = {
        "org": {"interfaceLang": "en", "hostname": "https://www.sefaria.org"},
        "org.il": {"interfaceLang": "he", "hostname": "https://www.sefaria.org.il"},
    }
    static_urls = [
        "",
        "/explore",
        "/texts",
        "/visualizations",
        "/educators",
        "/donate",
        "/supporters",
        "/mobile",
        "/daf-yomi",
        "/linker",
        "/jobs",
        "/help",
        "/metrics",
        "/sheets",
        "/collections",
        "/login",
        "/register",
        "/terms",
        "/testimonials",
        "/privacy-policy",
        "/updates",
        "/people",
        "/people/Talmud",
        "/william-davidson-talmud",
        "/nash-bravmann-collection",
    ]

    def __init__(self, hostSuffix="org", output_directory=STATICFILES_DIRS[0]):
        if hostSuffix in SefariaSiteMapGenerator.hostnames:
            self._interfaceLang = SefariaSiteMapGenerator.hostnames.get(hostSuffix).get("interfaceLang")
            self._hostname = SefariaSiteMapGenerator.hostnames.get(hostSuffix).get("hostname")
            self.output_directory = output_directory
            # Per instance: the scheduled job runs "org" then "org.il" in one process.
            self.sitemaps = []
            path = self.output_directory + "sitemaps/" + self._interfaceLang
            if not os.path.exists(path):
                os.makedirs(path)
        else:
            raise KeyError("Illegal hostname for SiteMapGenerator")

    def generate_texts_sitemaps(self):
        """
        Create sitemap for each text section for which content is available.
        Returns the number of files written (each sitemap can have only 50k URLs)
        """
        refs = library.ref_list()  # All refs at section level

        segment_level_categories = ("Tanakh", "Mishnah")
        for cat in segment_level_categories:
            books = library.get_indexes_in_corpus(cat, full_records=True)
            for book in books:
                refs += book.all_segment_refs()

        urls = [self._hostname + "/" + oref.url() for oref in refs]

        maps = list(chunks(urls, 40000))

        for n in range(len(maps)):
            self.write_urls(maps[n], "texts-sitemap%d.xml" % n)

        return len(maps)

    def generate_texts_toc_sitemap(self):
        """
        Creates a sitemap for each text table of contents page.
        """
        titles = library.get_toc_tree().flatten()
        urls = [self._hostname + "/" + Ref(title).url() for title in titles]
        self.write_urls(urls, "text-toc-sitemap.xml")

    def generate_categories_sitemap(self):
        """
        Creates sitemap for each category page.
        """
        toc = library.get_toc()

        def cat_paths(toc):
            paths = []
            for t in toc:
                cat = t.get("category", None)
                if cat:
                    cat = cat.replace(" ", "%20")
                    paths.append(cat)
                    try:
                        subpaths = cat_paths(t["contents"])
                    except KeyError:
                        continue
                    paths = paths + [cat + "/" + sp for sp in subpaths]
            return paths

        paths = cat_paths(toc)
        urls = [self._hostname + "/texts/" + p for p in paths]
        self.write_urls(urls, "categories-sitemap.xml")

    def generate_sheets_sitemap(self):
        """
        Creates a sitemap for each public source sheet.
        """
        query = {"status": "public", "noindex": {"$ne": True}}
        public = db.sheets.find(query).distinct("id")
        urls = [self._hostname + "/sheets/" + str(id) for id in public]
        self.write_urls(urls, "sheets-sitemap.xml")

    def generate_topics_sitemap(self):
        """
        Creates a sitemap for each topic that has at least one source or source sheet.
        """
        topics = TopicSet()
        topics = [
            topic
            for topic in topics
            if topic.should_display(min_sources=MIN_SOURCES_FOR_TOPIC_DISPLAY, textual_only=True)
        ]
        urls = [self._hostname + "/topics/" + topic.slug for topic in topics]
        self.write_urls(urls, "topics-sitemap.xml")

    def generate_static_sitemap(self):
        """
        Creates a sitemap of static content listed above.
        """
        # static_urls already start with "/" (the home page is "")
        self.write_urls([self._hostname + (url or "/") for url in self.static_urls], "static-sitemap.xml")

    def write_urls(self, urls, filename):
        """
        Writes the list of `urls` to `filename`.
        """

        def escape_url(url):
            return url.replace("&", "&amp;")

        content = ""
        for url in urls:
            content += f"<url><loc>{escape_url(url)}</loc></url>\n"

        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"{content}"
            "</urlset>"
        )

        out = self.output_directory + "sitemaps/" + self._interfaceLang + "/" + filename
        f = open(out, "w")
        f.write(xml)
        f.close()
        self.sitemaps.append(filename)

    def sitemap_url(self, filename):
        """
        Public URL of a sitemap file on this generator's own host. Not built from STATIC_URL: in
        production that is already absolute (and always on sefaria.org), and search engines only
        accept sitemaps on the host they describe.
        """
        return f"{self._hostname}/static/sitemaps/{self._interfaceLang}/{filename}"

    def generate_sitemap_index(self):
        now = datetime.now().strftime("%Y-%m-%d")
        xml = ""
        for m in self.sitemaps:
            xml += f"<sitemap><loc>{self.sitemap_url(m)}</loc><lastmod>{now}</lastmod></sitemap>"

        sitemapindex = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"{xml}"
            "</sitemapindex>"
        )

        out = self.output_directory + "sitemaps/" + self._interfaceLang + "/sitemapindex.xml"
        f = open(out, "w")
        f.write(sitemapindex)
        f.close()

    def generate_sitemaps(self):
        """
        Creates all sitemap files then creates and index file for all.
        """
        self.generate_static_sitemap()
        self.generate_sheets_sitemap()
        self.generate_texts_toc_sitemap()
        self.generate_categories_sitemap()
        self.generate_texts_sitemaps()
        self.generate_topics_sitemap()

        self.generate_sitemap_index()
