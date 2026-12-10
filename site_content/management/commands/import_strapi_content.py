from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from site_content.strapi_import import (
    GoogleStorageUploader,
    GraphQLSource,
    MediaHandler,
    SnapshotSource,
    StrapiImporter,
    known_media_urls,
)


class Command(BaseCommand):
    help = (
        "Import banners, modals, sidebar ads, products, call to actions, job postings and team members from "
        "Strapi (a snapshot directory or a live GraphQL endpoint). Documents that exist only as drafts are "
        "imported switched off. Safe to re-run."
    )

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--snapshot-dir", help="Snapshot root (holding graphql-direct/) or the graphql-direct dir.")
        source.add_argument("--strapi-url", help="Strapi base URL; only read-only GraphQL queries are sent.")
        parser.add_argument("--media-dir", help="Directory with the original media files, named as on the CDN.")
        parser.add_argument("--skip-media", action="store_true", help="Keep the original Strapi media URLs.")
        parser.add_argument(
            "--no-download", action="store_true", help="Do not download media missing from --media-dir."
        )
        parser.add_argument("--dry-run", action="store_true", help="Run everything, then roll back. Uploads nothing.")

    def build_uploader(self):
        bucket = getattr(settings, "SITE_CONTENT_IMAGE_BUCKET", None)
        if not bucket:
            raise CommandError("SITE_CONTENT_IMAGE_BUCKET is not set; set it or pass --skip-media.")
        return GoogleStorageUploader(bucket)

    def handle(self, *args, **options):
        if options["snapshot_dir"]:
            source = SnapshotSource(options["snapshot_dir"])
        else:
            source = GraphQLSource(options["strapi_url"])
        dry_run = options["dry_run"]
        if options["skip_media"]:
            media = MediaHandler(skip=True)
        else:
            media = MediaHandler(
                uploader=self.build_uploader(),
                media_dir=options["media_dir"],
                dry_run=dry_run,
                download=not options["no_download"],
                known_urls=known_media_urls(),
            )
        report = StrapiImporter(source, media=media, dry_run=dry_run).run()
        for line in report.lines():
            self.stdout.write(line)
