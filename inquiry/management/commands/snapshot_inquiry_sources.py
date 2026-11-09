"""Fetch exact public source versions to fingerprint; never approves rights or scholarship."""
import hashlib
import json
from urllib.parse import quote, urlencode
from urllib.request import urlopen
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from inquiry.models import Release, Source


class Command(BaseCommand):
    help = 'Fingerprint exact source versions for a draft release without storing or approving text.'

    def add_arguments(self, parser):
        parser.add_argument('--release', default='gittin-v1')

    def handle(self, *args, **options):
        release = Release.objects.get(pk=options['release'])
        if release.status != 'draft':
            raise CommandError('Published source snapshots are immutable.')
        results = []
        for source in Source.objects.filter(release=release):
            url = 'https://www.sefaria.org/api/v3/texts/' + quote(source.ref, safe='') + '?' + urlencode({
                'version': f'english|{source.version}', 'return_format': 'text_only', 'fill_in_missing_segments': '0'})
            try:
                with urlopen(url, timeout=20) as response:
                    data = json.load(response)
                versions = [v for v in data.get('versions', []) if v.get('versionTitle') == source.version]
                if data.get('ref') != source.ref or len(versions) != 1 or data.get('warnings'):
                    raise ValueError('Reference, version or warning check failed')
                text = versions[0].get('text')
                if not text:
                    raise ValueError('Missing exact version text')
                digest = hashlib.sha256(json.dumps(text, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
                results.append((source.pk, digest))
            except (OSError, ValueError, KeyError) as exc:
                raise CommandError(f'{source.ref}: could not verify exact source ({exc}). No fingerprints were committed.')
        with transaction.atomic():
            release = Release.objects.select_for_update().get(pk=release.pk)
            if release.status != 'draft':
                raise CommandError('Release was published during retrieval; no changes committed.')
            for pk, digest in results:
                source = Source.objects.get(pk=pk)
                source.text_hash = digest
                source.reviewed_by = source.reviewed_at = None
                source.save()
                self.stdout.write(f'{source.ref}: {digest}')
        self.stdout.write('Fingerprints saved. Rights and source fidelity still require explicit human review.')
