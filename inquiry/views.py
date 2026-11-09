import csv
import io
import json
import secrets
from functools import wraps
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from .models import Assessment, Edge, Node, Observation, Participation, Rating, Release, Source
from .services import catalog, import_history, profile, release_errors

RELEASE = 'gittin-v1'
BASELINE_KEYS = ['validity', 'attribution', 'evidence']
CORRECT = {'validity': 'distinct', 'attribution': 'separate', 'evidence': 'sources'}


def pilot_view(view):
    @wraps(view)
    @never_cache
    def wrapped(request, *args, **kwargs):
        if not getattr(settings, 'INQUIRY_PILOT_ENABLED', False):
            raise Http404
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Sign in to use the pilot.'}, status=401) if '/api/' in request.path else redirect(settings.LOGIN_URL + '?next=/inquiry/')
        release = Release.objects.filter(slug=RELEASE).first()
        if not release or (release.status != 'published' and not request.user.is_staff):
            raise Http404
        request.inquiry_release = release
        try:
            return view(request, *args, **kwargs)
        except ValidationError as exc:
            return JsonResponse({'error': ' '.join(exc.messages)}, status=422)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid JSON.'}, status=400)
    return wrapped


def body(request):
    if len(request.body) > 512_000:
        raise ValidationError('Payload exceeds the pilot limit.')
    data = json.loads(request.body)
    if not isinstance(data, dict):
        raise ValidationError('Expected a JSON object.')
    return data


def participation(request):
    queryset = Participation.objects.filter(user=request.user, release=request.inquiry_release, withdrawn_at__isnull=True)
    if connection.in_atomic_block:
        queryset = queryset.select_for_update()
    p = queryset.first()
    if not p:
        raise ValidationError('Consent is required before recording or personalizing activity.')
    return p


@pilot_view
@require_GET
@ensure_csrf_cookie
def index(request):
    return render(request, 'inquiry/index.html', {'release': request.inquiry_release, 'staff': request.user.is_staff, 'standalone': getattr(settings, 'INQUIRY_STANDALONE', False)})


@pilot_view
@require_GET
def state(request):
    p = Participation.objects.filter(user=request.user, release=request.inquiry_release, withdrawn_at__isnull=True).first()
    # Unconsented or not-yet-assigned participants cannot inspect intervention material.
    if not request.user.is_staff and (not p or not p.condition):
        return JsonResponse({'profile': profile(p) if p else {'consented': False}, 'catalog': None})
    condition = request.GET.get('condition') if request.user.is_staff else None
    condition = condition if condition in ['A', 'B', 'C'] else (p.condition if p and p.condition else 'C')
    data = catalog(request.inquiry_release, p if condition == 'C' else None)
    # Baselines share the source budget and question content; A orders by topic, B by editorial sequence.
    if condition != 'C':
        data['cards'].sort(key=lambda c: (c['tags'][0] if condition == 'A' else c['order'], c['order']))
        data.pop('exposure', None)
        if not request.user.is_staff:
            data.pop('nodes', None)
            data.pop('edges', None)
        for card in data['cards']:
            card.pop('reasons', None)
            card.pop('saved', None)
    return JsonResponse({'profile': profile(p) if p else {'consented': False}, 'catalog': data, 'condition': condition,
                         'preview': request.inquiry_release.status == 'draft', 'can_preview': request.user.is_staff})


@pilot_view
@require_POST
@transaction.atomic
def consent(request):
    data = body(request)
    if data.get('agree') is not True or data.get('adult') is not True:
        raise ValidationError('Confirm adult participation and consent.')
    p, _ = Participation.objects.get_or_create(user=request.user, release=request.inquiry_release, defaults={'rehearsal': request.inquiry_release.status != 'published'})
    if p.withdrawn_at:
        raise ValidationError('This participation was withdrawn; contact the study owner for reenrollment.')
    return JsonResponse(profile(p))


@pilot_view
@require_POST
@transaction.atomic
def baseline(request):
    data = body(request)
    p = Participation.objects.select_for_update().get(pk=participation(request).pk)
    if p.baseline is not None:
        return JsonResponse(profile(p))
    answers = data.get('answers')
    choices = {'validity': ['same', 'distinct', 'unsure'], 'attribution': ['separate', 'merge', 'unsure'], 'evidence': ['sources', 'clicks', 'unsure']}
    if not isinstance(answers, dict) or any(answers.get(k) not in v for k, v in choices.items()):
        raise ValidationError('Complete the three baseline items.')
    if data.get('interest') not in ['mechanism', 'textual', 'historical']:
        raise ValidationError('Choose an inquiry interest.')
    Release.objects.select_for_update().get(pk=request.inquiry_release.pk)
    stratum = sum(answers.get(k) == v for k, v in CORRECT.items()) >= 2
    counts = {c: 0 for c in ['A', 'B', 'C']}
    for prior in Participation.objects.filter(release=request.inquiry_release, withdrawn_at__isnull=True).exclude(condition=''):
        if (sum((prior.baseline or {}).get(k) == v for k, v in CORRECT.items()) >= 2) == stratum:
            counts[prior.condition] += 1
    p.condition = secrets.choice([c for c, count in counts.items() if count == min(counts.values())])
    p.baseline = {k: answers[k] for k in BASELINE_KEYS}
    p.baseline_at = timezone.now()
    p.interest = data['interest']
    p.save()
    return JsonResponse(profile(p))


@pilot_view
@require_POST
@transaction.atomic
def events(request):
    p, data = participation(request), body(request)
    if not p.condition:
        raise ValidationError('Complete the baseline first.')
    kind, target, event_id = data.get('kind'), data.get('target'), data.get('event_id')
    if not isinstance(target, str) or not 1 <= len(target) <= 200:
        raise ValidationError('Invalid observation target.')
    if kind not in ['exposure', 'interest', 'question_open', 'bridge_open']:
        raise ValidationError('Unsupported observation. Navigation cannot create assessment evidence.')
    if not isinstance(event_id, str) or not 1 <= len(event_id) <= 70:
        raise ValidationError('Supply a stable event ID of at most 70 characters.')
    if kind == 'exposure':
        if not Source.objects.filter(release=request.inquiry_release, ref=target).exists():
            raise ValidationError('Unknown source.')
    elif not Node.objects.filter(release=request.inquiry_release, key=target, kind='question').exists():
        raise ValidationError('Unknown question.')
    obj, created = Observation.objects.get_or_create(participation=p, event_id='session:' + event_id,
        defaults=dict(kind=kind, target=target, occurred_at=timezone.now(), coverage='link_open_only' if kind == 'exposure' else 'unknown'))
    if not created and (obj.kind != kind or obj.target != target):
        return JsonResponse({'error': 'Event ID already belongs to a different observation.'}, status=409)
    return JsonResponse({'accepted': True, 'duplicate': not created, 'readiness': 'unknown'})


@pilot_view
@require_POST
@transaction.atomic
def history(request):
    p = participation(request)
    if not p.condition:
        raise ValidationError('Complete the baseline first.')
    if p.condition != 'C' and not request.user.is_staff:
        raise ValidationError('History personalization is unavailable in this study condition.')
    return JsonResponse(import_history(p, body(request).get('records')))



@pilot_view
@require_POST
@transaction.atomic
def native_history(request):
    p = participation(request)
    if not p.condition or (p.condition != 'C' and not request.user.is_staff):
        raise ValidationError('History import is unavailable in this study condition.')
    if getattr(settings, 'INQUIRY_STANDALONE', False):
        raise ValidationError('Native history requires the integrated Sefaria deployment. Use a consented export here.')
    if body(request).get('confirm') is not True:
        raise ValidationError('Confirm import of your own Sefaria history.')
    from sefaria.model.user_profile import UserHistorySet
    records = [{'ref': entry.ref, 'timestamp': entry.time_stamp} for entry in
               UserHistorySet({'uid': request.user.id, 'book': 'Gittin'}, limit=1000)]
    return JsonResponse(import_history(p, records))


@pilot_view
@require_POST
@transaction.atomic
def assessment(request):
    p, data = participation(request), body(request)
    if not p.condition:
        raise ValidationError('Complete the baseline first.')
    phase, responses = data.get('phase'), data.get('responses')
    if phase not in ['immediate', 'delayed'] or not isinstance(responses, dict):
        raise ValidationError('Invalid assessment.')
    if set(responses) != {'explanation', 'mechanism', 'transfer'} or any(not isinstance(v, str) or not 20 <= len(v.strip()) <= 5000 for v in responses.values()):
        raise ValidationError('Each of the three responses must contain 20 to 5000 characters.')
    immediate = p.assessments.filter(phase='immediate').first()
    if phase == 'delayed' and (not immediate or timezone.now() < immediate.submitted_at + timezone.timedelta(days=5)):
        raise ValidationError('Delayed assessment opens five days after the immediate assessment.')
    _, created = Assessment.objects.get_or_create(participation=p, phase=phase, defaults={'responses': responses})
    return JsonResponse({'recorded': True, 'duplicate': not created, 'scoring': 'Awaiting independent human assessment; no mastery inferred.'})


@pilot_view
@require_POST
@transaction.atomic
def withdraw(request):
    p = Participation.objects.select_for_update().get(pk=participation(request).pk)
    # No retained learner answers or history; research deletion is immediate in this bounded pilot.
    p.observations.all().delete()
    p.assessments.all().delete()
    p.baseline = None
    p.condition = ''
    p.interest = ''
    p.withdrawn_at = timezone.now()
    p.save()
    return JsonResponse({'deleted': True, 'note': 'Active pilot history and assessment responses deleted. Backup expiry follows the hosting retention policy.'})


@pilot_view
@require_GET
def my_export(request):
    p = participation(request)
    return JsonResponse({'profile': profile(p), 'observations': list(p.observations.values('event_id', 'kind', 'target', 'coverage', 'origin', 'occurred_at')),
                         'assessments': list(p.assessments.values('phase', 'responses', 'submitted_at', 'rubric_version'))}, json_dumps_params={'indent': 2})


@pilot_view
@require_GET
def review_queue(request):
    if not request.user.is_staff:
        return JsonResponse({'error': 'Staff access required.'}, status=403)
    release = request.inquiry_release
    # Condition and user identity deliberately excluded from the rating queue.
    assessments = list(Assessment.objects.filter(participation__release=release, participation__withdrawn_at__isnull=True)
        .exclude(ratings__reviewer=request.user).exclude(participation__user=request.user).values('id', 'phase', 'responses', 'rubric_version'))
    return JsonResponse({'errors': release_errors(release), 'assessments': assessments,
        'nodes': list(Node.objects.filter(release=release).values('id', 'key', 'title', 'body', 'attribution', 'source_keys', 'reviewed_at')),
        'sources': list(Source.objects.filter(release=release).values('id', 'key', 'ref', 'url', 'version', 'text_hash', 'rights', 'reviewed_at')),
        'edges': list(Edge.objects.filter(release=release).values('id', 'subject__key', 'predicate', 'object__key', 'rationale', 'source_keys', 'reviewed_at'))})


@pilot_view
@require_POST
@transaction.atomic
def review(request):
    if not request.user.is_staff:
        return JsonResponse({'error': 'Staff access required.'}, status=403)
    data = body(request)
    release = Release.objects.select_for_update().get(pk=request.inquiry_release.pk)
    if release.status == 'published':
        raise ValidationError('Published releases are immutable.')
    if type(data.get('id')) is not int or data['id'] <= 0 or data.get('type') not in ['node', 'edge', 'source']:
        raise ValidationError('Invalid review object.')
    model = {'node': Node, 'edge': Edge, 'source': Source}.get(data.get('type'))
    if not model:
        raise ValidationError('Choose node, edge or source.')
    obj = model.objects.filter(release=release, pk=data.get('id')).first()
    if not obj or data.get('confirm') is not True:
        raise ValidationError('An explicit review confirmation is required.')
    if isinstance(obj, Source):
        digest = data.get('text_hash', '')
        import re
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or data.get('rights') not in ['link_only', 'permitted']:
            raise ValidationError('Verify the exact source snapshot hash and rights before approval.')
        obj.text_hash, obj.rights = digest, data['rights']
    obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
    obj.full_clean()
    obj.save()
    return JsonResponse({'reviewed': True})


@pilot_view
@require_POST
@transaction.atomic
def publish(request):
    if not request.user.is_staff:
        return JsonResponse({'error': 'Staff access required.'}, status=403)
    release = Release.objects.select_for_update().get(pk=request.inquiry_release.pk)
    errors = release_errors(release)
    if errors:
        return JsonResponse({'error': 'Publication blocked pending review.', 'issues': errors}, status=422)
    release.status, release.published_at = 'published', timezone.now()
    release.save(update_fields=['status', 'published_at'])
    return JsonResponse({'published': True})


@pilot_view
@require_POST
@transaction.atomic
def rate(request):
    if not request.user.is_staff:
        return JsonResponse({'error': 'Staff access required.'}, status=403)
    data = body(request)
    if type(data.get('assessment_id')) is not int or data['assessment_id'] <= 0:
        raise ValidationError('Invalid assessment ID.')
    scores = data.get('scores')
    if not isinstance(scores, list) or len(scores) != 5 or any(type(v) is not int or not 0 <= v <= 3 for v in scores):
        raise ValidationError('Supply five integer rubric scores between zero and three.')
    if not isinstance(data.get('rationale'), str) or not 10 <= len(data['rationale']) <= 3000:
        raise ValidationError('Supply a scoring rationale between 10 and 3000 characters.')
    a = Assessment.objects.filter(pk=data.get('assessment_id'), participation__release=request.inquiry_release,
                                  participation__withdrawn_at__isnull=True).exclude(participation__user=request.user).first()
    if not a:
        raise ValidationError('Assessment not available for independent rating.')
    if not Participation.objects.select_for_update().filter(pk=a.participation_id, withdrawn_at__isnull=True).exists():
        raise ValidationError('Participation was withdrawn.')
    rating, created = Rating.objects.get_or_create(assessment=a, reviewer=request.user,
        defaults={'scores': scores, 'rationale': data['rationale'], 'misconception': data.get('misconception') is True})
    return JsonResponse({'recorded': True, 'duplicate': not created})


@pilot_view
@require_GET
def study_export(request):
    if not request.user.is_staff:
        return JsonResponse({'error': 'Staff access required.'}, status=403)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['participant_id', 'release', 'revision', 'condition', 'baseline_correct', 'phase', 'reviewer_id', 'scores', 'total', 'misconception'])
    # Draft rehearsals are excluded. Raw free text and account IDs are never included.
    for a in Assessment.objects.filter(participation__release__status='published', participation__release=request.inquiry_release, participation__rehearsal=False,
                                       participation__withdrawn_at__isnull=True).select_related('participation').prefetch_related('ratings'):
        p = a.participation
        baseline_score = sum((p.baseline or {}).get(k) == v for k, v in CORRECT.items())
        for r in a.ratings.all():
            writer.writerow([p.participant_id, p.release_id, request.inquiry_release.revision, p.condition, baseline_score, a.phase,
                             r.reviewer_id, json.dumps(r.scores), sum(r.scores), r.misconception])
    response = HttpResponse(output.getvalue(), content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="gittin-pilot-ratings.csv"'
    return response



@pilot_view
@require_GET
def study_summary(request):
    if not request.user.is_staff:
        return JsonResponse({'error': 'Staff access required.'}, status=403)
    results = {}
    for condition in ['A', 'B', 'C']:
        participants = Participation.objects.filter(release=request.inquiry_release, condition=condition, withdrawn_at__isnull=True, rehearsal=request.inquiry_release.status != 'published')
        phases = {}
        for phase in ['immediate', 'delayed']:
            assessments = Assessment.objects.filter(participation__in=participants, phase=phase).prefetch_related('ratings')
            totals, disagreements = [], 0
            for item in assessments:
                ratings = list(item.ratings.all())
                if len(ratings) >= 2:
                    totals.append(sum(sum(r.scores) for r in ratings) / len(ratings))
                    if any(max(r.scores[i] for r in ratings) - min(r.scores[i] for r in ratings) > 1 for i in range(5)):
                        disagreements += 1
            phases[phase] = {'submitted': assessments.count(), 'missing': participants.count() - assessments.count(),
                'independently_scored': len(totals), 'mean_total': sum(totals) / len(totals) if totals else None,
                'needs_adjudication': disagreements}
        results[condition] = {'assigned': participants.count(), 'outcomes': phases}
    return JsonResponse({'release': request.inquiry_release.slug, 'revision': request.inquiry_release.revision,
                         'rehearsal_only': request.inquiry_release.status != 'published', 'conditions': results,
                         'interpretation': 'Descriptive feasibility results only. No efficacy or statistical significance is established. Small cohorts remain restricted to authorized staff.'})


@require_GET
@never_cache
def demo(request):
    # This route is unavailable in the integrated deployment, even if the feature is enabled.
    if not getattr(settings, 'INQUIRY_STANDALONE', False) or not getattr(settings, 'INQUIRY_DEMO_LOGIN', False) or request.META.get('REMOTE_ADDR') not in ['127.0.0.1', '::1']:
        raise Http404
    return redirect('inquiry:atlas')
