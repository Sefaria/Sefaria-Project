import json


def page(title="The Seven Days", refs=("Genesis 1:1-3",), body="", **more):
    manifest = {"v": 1, "title": title, "refs": [{"ref": r} for r in refs], **more}
    return (
        "<!doctype html><html><head>"
        f'<script type="application/json" id="sefaria-asset">{json.dumps(manifest)}</script>'
        f"</head><body>{body}</body></html>"
    )
