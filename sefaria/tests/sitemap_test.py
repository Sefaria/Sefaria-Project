"""
Tests for the sitemap index: child URLs are on the generator's own host, and each host's index
lists only its own files, once.
"""

import re

from sefaria.sitemap import SefariaSiteMapGenerator


def _index_locs(generator, output_dir):
    generator.generate_sitemap_index()
    with open(output_dir + f"sitemaps/{generator._interfaceLang}/sitemapindex.xml") as f:
        return re.findall(r"<loc>([^<]*)</loc>", f.read())


def test_index_urls_are_on_own_host(tmp_path):
    out = str(tmp_path) + "/"
    for suffix, expected_prefix in [
        ("org", "https://www.sefaria.org/static/sitemaps/en/"),
        ("org.il", "https://www.sefaria.org.il/static/sitemaps/he/"),
    ]:
        gen = SefariaSiteMapGenerator(suffix, out)
        gen.sitemaps = ["static-sitemap.xml", "texts-sitemap0.xml"]
        assert _index_locs(gen, out) == [
            expected_prefix + "static-sitemap.xml",
            expected_prefix + "texts-sitemap0.xml",
        ]


def test_static_sitemap_has_single_slashes(tmp_path):
    out = str(tmp_path) + "/"
    gen = SefariaSiteMapGenerator("org", out)
    gen.generate_static_sitemap()
    with open(out + "sitemaps/en/static-sitemap.xml") as f:
        locs = re.findall(r"<loc>([^<]*)</loc>", f.read())
    assert locs[0] == "https://www.sefaria.org/"
    assert "https://www.sefaria.org/explore" in locs
    assert not any("//" in loc.removeprefix("https://") for loc in locs)


def test_generators_do_not_share_the_file_list(tmp_path):
    out = str(tmp_path) + "/"
    org = SefariaSiteMapGenerator("org", out)
    org.write_urls(["https://www.sefaria.org/texts"], "static-sitemap.xml")
    il = SefariaSiteMapGenerator("org.il", out)
    il.write_urls(["https://www.sefaria.org.il/texts"], "static-sitemap.xml")

    assert org.sitemaps == ["static-sitemap.xml"]
    assert il.sitemaps == ["static-sitemap.xml"]
