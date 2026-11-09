"""Pilot data is relational; Sefaria text and history collections are never mutated."""
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Release(models.Model):
    slug = models.SlugField(primary_key=True)
    title = models.CharField(max_length=200)
    revision = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=16, default='draft', choices=[('draft', 'Draft'), ('published', 'Published')])
    published_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.title} v{self.revision} ({self.status})'


class ReleaseContent(models.Model):
    release = models.ForeignKey(Release, on_delete=models.CASCADE)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if Release.objects.filter(pk=self.release_id, status='published').exists():
            raise ValidationError('Published releases are immutable. Create a new release to revise content.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.release.status == 'published':
            raise ValidationError('Published release content cannot be deleted.')
        return super().delete(*args, **kwargs)


class Source(ReleaseContent):
    key = models.CharField(max_length=40)
    ref = models.CharField(max_length=200)
    version = models.CharField(max_length=200, default='William Davidson Edition - English')
    language = models.CharField(max_length=12, default='en')
    url = models.URLField()
    text_hash = models.CharField(max_length=64, blank=True)
    rights = models.CharField(max_length=16, default='pending', choices=[('pending', 'Pending'), ('link_only', 'Link only'), ('permitted', 'Permitted')])
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['release', 'key'], name='inquiry_source_key')]

    def __str__(self):
        return self.ref


class Node(ReleaseContent):
    key = models.CharField(max_length=40)
    kind = models.CharField(max_length=16, choices=[(v, v.title()) for v in ['concept', 'question', 'answer', 'goal']])
    title = models.CharField(max_length=250)
    body = models.TextField(blank=True)
    attribution = models.CharField(max_length=250, blank=True)
    source_keys = models.JSONField(default=list, blank=True)
    tags = models.JSONField(default=list, blank=True)
    bridge = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['release', 'key'], name='inquiry_node_key')]
        ordering = ['order', 'key']

    def clean(self):
        if not isinstance(self.source_keys, list) or any(not isinstance(k, str) for k in self.source_keys):
            raise ValidationError('Source keys must be a list of strings.')
        if not isinstance(self.tags, list) or any(tag not in ['mechanism', 'textual', 'historical'] for tag in self.tags):
            raise ValidationError('Tags must be a list of supported inquiry interests.')

    def __str__(self):
        return f'{self.key}: {self.title}'


class Edge(ReleaseContent):
    subject = models.ForeignKey(Node, related_name='outgoing', on_delete=models.CASCADE)
    predicate = models.CharField(max_length=24, choices=[(v, v) for v in ['answers', 'challenges', 'uses_concept', 'helpful_before', 'required_before', 'motivated_by']])
    object = models.ForeignKey(Node, related_name='incoming', on_delete=models.CASCADE)
    rationale = models.TextField()
    source_keys = models.JSONField(default=list, blank=True)
    audience = models.CharField(max_length=200, default='Adult learners studying Gittin with translation')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['release', 'subject', 'predicate', 'object'], name='inquiry_unique_edge')]

    def clean(self):
        if self.subject.release_id != self.release_id or self.object.release_id != self.release_id:
            raise ValidationError('Edge endpoints must belong to the same release.')
        pairs = {'answers': [('answer', 'question')], 'challenges': [('answer', 'answer')],
                 'uses_concept': [('question', 'concept')], 'helpful_before': [('concept', 'question'), ('concept', 'goal')],
                 'required_before': [('concept', 'concept'), ('concept', 'question')], 'motivated_by': [('question', 'question')]}
        if (self.subject.kind, self.object.kind) not in pairs.get(self.predicate, []):
            raise ValidationError('Invalid node types for this predicate.')


class Participation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    release = models.ForeignKey(Release, on_delete=models.PROTECT)
    participant_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    rehearsal = models.BooleanField(default=False)
    consent_version = models.CharField(max_length=30, default='pilot-v1')
    consented_at = models.DateTimeField(default=timezone.now)
    condition = models.CharField(max_length=1, blank=True)
    baseline = models.JSONField(null=True, blank=True)
    baseline_at = models.DateTimeField(null=True, blank=True)
    interest = models.CharField(max_length=30, default='mechanism')
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'release'], name='inquiry_participation')]


class Observation(models.Model):
    participation = models.ForeignKey(Participation, on_delete=models.CASCADE, related_name='observations')
    event_id = models.CharField(max_length=80)
    kind = models.CharField(max_length=20, choices=[(v, v) for v in ['exposure', 'interest', 'question_open', 'bridge_open']])
    target = models.CharField(max_length=200)
    occurred_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    origin = models.CharField(max_length=16, default='session')
    coverage = models.CharField(max_length=30, default='unknown')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['participation', 'event_id'], name='inquiry_event_identity')]


class Assessment(models.Model):
    participation = models.ForeignKey(Participation, on_delete=models.CASCADE, related_name='assessments')
    phase = models.CharField(max_length=16, choices=[('immediate', 'Immediate'), ('delayed', 'Delayed')])
    responses = models.JSONField()
    rubric_version = models.CharField(max_length=30, default='explanation-v1')
    submitted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['participation', 'phase'], name='inquiry_assessment_phase')]


class Rating(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='ratings')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    scores = models.JSONField()
    misconception = models.BooleanField(default=False)
    rationale = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['assessment', 'reviewer'], name='inquiry_independent_rating')]
