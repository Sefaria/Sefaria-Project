"""Explicit evidence semantics and deterministic, inspectable pilot recommendations."""
import hashlib
import re
from datetime import datetime, timezone as dt_timezone
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Assessment, Edge, Node, Observation, Participation, Source


def release_errors(release):
    errors = []
    nodes = list(Node.objects.filter(release=release))
    sources = {s.key: s for s in Source.objects.filter(release=release)}
    edges = list(Edge.objects.filter(release=release).select_related('subject', 'object'))
    if len([n for n in nodes if n.kind == 'question']) < 12:
        errors.append('At least 12 reviewed questions are required.')
    if not sources:
        errors.append('A source manifest is required.')
    for s in sources.values():
        if not s.reviewed_by_id or not s.reviewed_at or not re.fullmatch(r'[0-9a-f]{64}', s.text_hash) or s.rights == 'pending':
            errors.append(f'Source {s.key} needs a verified snapshot hash, rights decision and scholarly review.')
    for obj in nodes + edges:
        label = getattr(obj, 'key', f'edge {obj.pk}')
        if not obj.reviewed_by_id or not obj.reviewed_at:
            errors.append(f'{label} needs human review.')
        if not isinstance(obj.source_keys, list) or any(k not in sources for k in obj.source_keys):
            errors.append(f'{label} has invalid source anchors.')
        if isinstance(obj, Node) and obj.kind in ['answer', 'question'] and not obj.source_keys:
            errors.append(f'{label} needs source anchors.')
        if isinstance(obj, Node) and obj.kind == 'answer' and not obj.attribution:
            errors.append(f'{label} needs attribution.')
        if isinstance(obj, (Node, Edge)):
            try:
                obj.clean()
            except ValidationError as exc:
                errors.extend(exc.messages)
            if isinstance(obj, Edge) and obj.predicate in ['answers', 'challenges'] and not obj.source_keys:
                errors.append(f'{label} needs evidence.')
    required = {}
    for e in edges:
        if e.predicate == 'required_before':
            required.setdefault(e.subject_id, []).append(e.object_id)
    visiting, visited = set(), set()
    def cyclic(node):
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        if any(cyclic(child) for child in required.get(node, [])):
            return True
        visiting.remove(node)
        visited.add(node)
        return False
    if any(cyclic(node) for node in required):
        errors.append('Required learning dependencies contain a cycle.')
    for q in [n for n in nodes if n.kind == 'question']:
        if not q.bridge:
            errors.append(f'{q.key} needs a bridge.')
    return errors


def catalog(release, participation=None):
    nodes = list(Node.objects.filter(release=release))
    sources = list(Source.objects.filter(release=release))
    edges = list(Edge.objects.filter(release=release).select_related('subject', 'object'))
    observations = list(participation.observations.all()) if participation else []
    opened = {o.target for o in observations if o.kind == 'question_open'}
    encountered = {o.target for o in observations if o.kind == 'exposure'}
    saved = {o.target for o in observations if o.kind == 'interest'}
    saved_tags = {tag for n in nodes if n.key in saved for tag in n.tags}
    cards = []
    for n in nodes:
        if n.kind != 'question':
            continue
        matching_sources = [s for s in sources if s.key in n.source_keys]
        exposure = any(any(s.ref == ref or s.ref.startswith(ref + ':') for s in matching_sources) for ref in encountered)
        interest = participation.interest if participation else 'mechanism'
        reason = ['Matches your selected interest.'] if interest in n.tags else ['Offers another direction for inquiry.']
        if saved_tags.intersection(n.tags):
            reason.append('Relates to a question you saved; this is an interest signal only.')
        if exposure:
            reason.append('Connects to a source you opened; segment coverage and comprehension remain unknown.')
        reason.append('An optional bridge is available. Readiness has not been inferred from browsing.')
        answers = [e.subject for e in edges if e.predicate == 'answers' and e.object_id == n.pk]
        cards.append({'id': n.key, 'title': n.title, 'body': n.body, 'tags': n.tags, 'bridge': n.bridge,
                      'sources': [dict(key=s.key, ref=s.ref, url=s.url, version=s.version, rights=s.rights) for s in matching_sources],
                      'answers': [dict(title=a.title, body=a.body, attribution=a.attribution, sources=a.source_keys) for a in answers],
                      'reasons': reason, 'saved': n.key in saved,
                      'score': (3 if interest in n.tags else 0) + (2 if saved_tags.intersection(n.tags) else 0) + int(exposure) + (0 if n.key in opened else 1), 'order': n.order})
    cards.sort(key=lambda c: (-c['score'], c['order']))
    for c in cards:
        c.pop('score')
    return {'release': release.slug, 'revision': release.revision, 'status': release.status,
            'cards': cards, 'nodes': [dict(id=n.key, kind=n.kind, title=n.title) for n in nodes],
            'edges': [dict(subject=e.subject.key, predicate=e.predicate, object=e.object.key, rationale=e.rationale) for e in edges],
            'exposure': [dict(ref=o.target, coverage=o.coverage, origin=o.origin) for o in observations if o.kind == 'exposure'],
            'readiness': 'unknown', 'assessment_count': participation.assessments.count() if participation else 0}


def normalize_history_ref(raw):
    """Native runs use Ref. The dependency-free preview accepts only its bounded corpus."""
    from django.conf import settings
    if not isinstance(raw, str) or len(raw) > 200:
        raise ValueError('Invalid reference')
    if not getattr(settings, 'INQUIRY_STANDALONE', False):
        from sefaria.model import Ref
        from sefaria.system.exceptions import InputError
        try:
            ref = Ref(raw)
            if ref.book != 'Gittin' or ref.starting_ref().section_ref().normal() not in ['Gittin 32a', 'Gittin 32b', 'Gittin 33a', 'Gittin 33b'] or ref.ending_ref().section_ref().normal() not in ['Gittin 32a', 'Gittin 32b', 'Gittin 33a', 'Gittin 33b']:
                raise ValueError('Outside the pilot corpus')
            return ref.normal(), 'segment' if ref.is_segment_level() else 'page_or_range'
        except (InputError, IndexError):
            raise ValueError('Unresolved or broad reference')
    match = re.fullmatch(r'Gittin[ ._]+(32[ab]|33[ab])(?:[.:](\d{1,2}))?', raw.strip(), re.I)
    if not match:
        raise ValueError('Unresolved or outside the bounded preview corpus')
    page, segment = match.groups()
    if segment and not 1 <= int(segment) <= 40:
        raise ValueError('Unresolved segment')
    return f'Gittin {page.lower()}' + (f':{int(segment)}' if segment else ''), 'segment' if segment else 'page'


@transaction.atomic
def import_history(participation, records):
    if not isinstance(records, list) or len(records) > 1000:
        raise ValidationError('Supply at most 1000 records in a JSON array.')
    report = {'accepted': 0, 'duplicates': 0, 'unresolved': []}
    for i, row in enumerate(records):
        try:
            if not isinstance(row, dict):
                raise ValueError('Record must be an object')
            ref, precision = normalize_history_ref(row.get('ref'))
            value = row.get('timestamp', row.get('time_stamp'))
            occurred = None
            if value is not None:
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    raise ValueError('Timestamp must be Unix seconds, or omitted')
                occurred = datetime.fromtimestamp(value, tz=dt_timezone.utc)
            external = row.get('event_id')
            if external is not None and (not isinstance(external, str) or len(external) > 100):
                raise ValueError('Invalid event ID')
            identity = external or f'{ref}|{value}'
            event_id = 'import:' + hashlib.sha256(identity.encode()).hexdigest()
            observation, created = Observation.objects.get_or_create(participation=participation, event_id=event_id,
                defaults=dict(kind='exposure', target=ref, occurred_at=occurred, origin='import', coverage=precision + '_open_only'))
            if not created and (observation.target != ref or observation.occurred_at != occurred):
                raise ValueError('Event ID conflicts with a different imported observation')
            report['accepted' if created else 'duplicates'] += 1
        except (ValueError, TypeError, OverflowError, OSError) as exc:
            report['unresolved'].append({'row': i + 1, 'reason': str(exc)})
    report['note'] = 'Opens indicate exposure only. Missing timestamps remain unknown. Without event IDs, identical ref and timestamp records collapse.'
    return report


def profile(participation):
    return {'consented': True, 'participant_id': str(participation.participant_id), 'condition': participation.condition,
            'baseline_complete': participation.baseline is not None, 'interest': participation.interest,
            'assessments': list(participation.assessments.values_list('phase', flat=True)),
            'delayed_available_at': (participation.assessments.filter(phase='immediate').first().submitted_at + timezone.timedelta(days=5)).isoformat()
                if participation.assessments.filter(phase='immediate').exists() else None}
