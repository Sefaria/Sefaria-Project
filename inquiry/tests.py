import json
from datetime import timedelta
from io import StringIO
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import Assessment, Edge, Node, Observation, Participation, Rating, Release, Source
from .services import catalog, import_history, release_errors


class PilotTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_inquiry_pilot', stdout=StringIO())
        cls.user = get_user_model().objects.create_user(username='learner')
        cls.other = get_user_model().objects.create_user(username='other')
        cls.staff = get_user_model().objects.create_user(username='editor', is_staff=True)
        cls.release = Release.objects.get()

    def setUp(self):
        self.client.force_login(self.staff)

    def post(self, route, data):
        return self.client.post(f'/inquiry/api/{route}/', json.dumps(data), content_type='application/json')

    def join(self, user=None, condition='C'):
        return Participation.objects.create(user=user or self.staff, release=self.release, condition=condition,
            baseline={'validity': 'distinct', 'attribution': 'separate', 'evidence': 'sources'}, baseline_at=timezone.now())

    def publish_fixture(self):
        Release.objects.filter(pk=self.release.pk).update(status='published', published_at=timezone.now())
        self.release.refresh_from_db()

    def test_seed_is_idempotent_and_preserves_reviews(self):
        count = Node.objects.count()
        node = Node.objects.first(); node.reviewed_by = self.staff; node.reviewed_at = timezone.now(); node.save()
        call_command('seed_inquiry_pilot', stdout=StringIO())
        self.assertEqual(Node.objects.count(), count)
        self.assertEqual(Node.objects.get(pk=node.pk).reviewed_by, self.staff)

    def test_draft_is_staff_only(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/inquiry/').status_code, 404)

    @override_settings(INQUIRY_PILOT_ENABLED=False)
    def test_feature_flag_blocks_page_and_api(self):
        self.assertEqual(self.client.get('/inquiry/').status_code, 404)
        self.assertEqual(self.post('consent', {'adult': True, 'agree': True}).status_code, 404)

    def test_unauthenticated_api_and_cache_policy(self):
        self.client.logout()
        response = self.client.get('/inquiry/api/state/')
        self.assertEqual(response.status_code, 401)
        self.assertIn('no-store', response['Cache-Control'])

    def test_consent_required(self):
        self.assertEqual(self.post('events', {'kind': 'exposure', 'target': 'Gittin 33a:8', 'event_id': 'a'}).status_code, 422)
        self.assertEqual(Observation.objects.count(), 0)

    def test_csrf_enforced(self):
        client = Client(enforce_csrf_checks=True); client.force_login(self.staff)
        self.assertEqual(client.post('/inquiry/api/consent/', '{}', content_type='application/json').status_code, 403)

    def test_consent_is_idempotent_and_requires_explicit_checks(self):
        self.assertEqual(self.post('consent', {'adult': True}).status_code, 422)
        for _ in range(2):
            self.assertEqual(self.post('consent', {'adult': True, 'agree': True}).status_code, 200)
        self.assertEqual(Participation.objects.count(), 1)

    def test_baseline_assigns_once_and_ignores_client_condition(self):
        self.post('consent', {'adult': True, 'agree': True})
        data = {'answers': {'validity': 'distinct', 'attribution': 'separate', 'evidence': 'sources'}, 'interest': 'mechanism', 'condition': 'X'}
        result = self.post('baseline', data).json()
        self.assertIn(result['condition'], ['A', 'B', 'C'])
        self.assertEqual(self.post('baseline', dict(data, interest='historical')).json()['condition'], result['condition'])
        self.assertEqual(Participation.objects.get().interest, 'mechanism')

    def test_prebaseline_participant_cannot_inspect_intervention(self):
        self.publish_fixture(); self.client.force_login(self.user)
        self.post('consent', {'adult': True, 'agree': True})
        self.assertIsNone(self.client.get('/inquiry/api/state/').json()['catalog'])
        self.assertEqual(self.post('events', {'kind': 'interest', 'target': 'Q01', 'event_id': 'a'}).status_code, 422)

    def test_learner_cannot_override_condition(self):
        self.publish_fixture(); self.join(self.user, 'A'); self.client.force_login(self.user)
        result = self.client.get('/inquiry/api/state/?condition=C').json()
        self.assertEqual(result['condition'], 'A')
        self.assertNotIn('reasons', result['catalog']['cards'][0])
        self.assertNotIn('nodes', result['catalog'])
        self.assertEqual(self.post('history', {'records': []}).status_code, 422)

    def test_import_is_idempotent_and_no_mastery_is_created(self):
        p = self.join()
        records = [{'ref': 'Gittin.33a', 'timestamp': 1700000000}, {'ref': 'Gittin 33a:8', 'event_id': 'visit1'}, {'ref': 'Gittin'}, {'ref': 'Unknown 3'}]
        report = import_history(p, records)
        self.assertEqual(report['accepted'], 2); self.assertEqual(len(report['unresolved']), 2)
        self.assertEqual(import_history(p, records)['duplicates'], 2)
        self.assertEqual(Assessment.objects.count(), 0)
        self.assertEqual(catalog(self.release, p)['readiness'], 'unknown')
        self.assertIsNone(p.observations.get(event_id__startswith='import:', target='Gittin 33a:8').occurred_at)
        self.assertEqual(p.observations.count(), 2)

    def test_import_handles_invalid_rows_without_fabrication(self):
        p = self.join()
        result = import_history(p, [None, {'ref': 'Gittin 33a', 'timestamp': 'yesterday'}, {'ref': 'Gittin 33a:0'}, {'ref': 'Gittin 33a:1', 'timestamp': 1e100}])
        self.assertEqual(result['accepted'], 0)
        self.assertEqual(len(result['unresolved']), 4)

    def test_event_identity_cannot_be_reused_for_another_target(self):
        self.join()
        self.assertEqual(self.post('events', {'kind': 'exposure', 'target': 'Gittin 33a:8', 'event_id': 'x'}).status_code, 200)
        self.assertEqual(self.post('events', {'kind': 'exposure', 'target': 'Gittin 33a:9', 'event_id': 'x'}).status_code, 409)
        self.assertEqual(Observation.objects.count(), 1)

    def test_navigation_rejects_assessment_events(self):
        self.join()
        self.assertEqual(self.post('events', {'kind': 'mastery', 'target': 'Q01', 'event_id': 'x'}).status_code, 422)
        self.assertEqual(Assessment.objects.count(), 0)

    def test_private_export_cannot_select_another_user(self):
        p = self.join(); other = self.join(self.other)
        Observation.objects.create(participation=other, event_id='other-event', kind='exposure', target='Gittin 33a:9')
        response = self.client.get(f'/inquiry/api/my-export/?user={self.other.pk}').json()
        self.assertEqual(response['profile']['participant_id'], str(p.participant_id))
        self.assertEqual(response['observations'], [])

    def test_withdrawal_deletes_personal_evidence_and_blocks_new_writes(self):
        p = self.join()
        Observation.objects.create(participation=p, event_id='a', kind='exposure', target='Gittin 33a:8')
        Assessment.objects.create(participation=p, phase='immediate', responses={'example': 'private'})
        self.assertEqual(self.post('withdraw', {}).status_code, 200)
        self.assertEqual(Observation.objects.count(), 0); self.assertEqual(Assessment.objects.count(), 0)
        p.refresh_from_db(); self.assertIsNone(p.baseline); self.assertIsNotNone(p.withdrawn_at)
        self.assertEqual(self.post('history', {'records': []}).status_code, 422)
        self.assertEqual(self.post('consent', {'adult': True, 'agree': True}).status_code, 422)

    def test_assessment_is_not_navigation_and_delayed_window_enforced(self):
        p = self.join()
        responses = {k: 'This is a sufficiently long independent response.' for k in ['explanation', 'mechanism', 'transfer']}
        self.assertEqual(self.post('assessment', {'phase': 'delayed', 'responses': responses}).status_code, 422)
        self.assertEqual(self.post('assessment', {'phase': 'immediate', 'responses': responses}).status_code, 200)
        self.assertTrue(self.post('assessment', {'phase': 'immediate', 'responses': responses}).json()['duplicate'])
        self.assertEqual(self.post('assessment', {'phase': 'delayed', 'responses': responses}).status_code, 422)
        Assessment.objects.filter(participation=p).update(submitted_at=timezone.now() - timedelta(days=7))
        self.assertEqual(self.post('assessment', {'phase': 'delayed', 'responses': responses}).status_code, 200)
        self.assertEqual(Rating.objects.count(), 0)

    def test_publication_fails_without_reviews(self):
        result = self.post('publish', {})
        self.assertEqual(result.status_code, 422)
        self.release.refresh_from_db(); self.assertEqual(self.release.status, 'draft')
        self.assertTrue(any('snapshot' in e for e in release_errors(self.release)))

    def test_edge_types_and_dependency_cycles_checked(self):
        a, b = list(Node.objects.filter(kind='concept')[:2])
        for subject, obj in [(a, b), (b, a)]:
            Edge.objects.create(release=self.release, subject=subject, object=obj, predicate='required_before', rationale='test')
        self.assertIn('Required learning dependencies contain a cycle.', release_errors(self.release))
        edge = Edge(release=self.release, subject=a, object=b, predicate='answers', rationale='invalid')
        with self.assertRaises(ValidationError): edge.clean()

    def test_reviews_require_source_hash_and_staff(self):
        source = Source.objects.first()
        self.assertEqual(self.post('review', {'type': 'source', 'id': source.pk, 'confirm': True}).status_code, 422)
        self.assertEqual(self.post('review', {'type': 'source', 'id': source.pk, 'confirm': True, 'text_hash': 'a' * 64, 'rights': 'link_only'}).status_code, 200)
        self.publish_fixture(); self.client.force_login(self.user); self.join(self.user)
        self.assertEqual(self.post('review', {'type': 'node', 'id': Node.objects.first().pk, 'confirm': True}).status_code, 403)

    def test_published_content_is_immutable(self):
        self.publish_fixture()
        node = Node.objects.first(); node.title = 'overwrite'
        with self.assertRaises(ValidationError): node.save()
        with self.assertRaises(ValidationError): node.delete()

    def test_rating_requires_independent_staff_and_stays_blinded(self):
        self.publish_fixture(); p = self.join(self.user)
        a = Assessment.objects.create(participation=p, phase='immediate', responses={'explanation': 'Example response'})
        queue = self.client.get('/inquiry/api/review-queue/').json()
        self.assertNotIn('condition', queue['assessments'][0]); self.assertNotIn('user', queue['assessments'][0])
        self.assertEqual(self.post('rate', {'assessment_id': a.pk, 'scores': [3]*5, 'rationale': 'Specific scoring rationale.'}).status_code, 200)
        self.client.force_login(self.user)
        self.assertEqual(self.post('rate', {'assessment_id': a.pk, 'scores': [3]*5, 'rationale': 'Specific scoring rationale.'}).status_code, 403)

    def test_study_export_excludes_raw_answers_and_draft_rehearsals(self):
        p = self.join(self.user)
        a = Assessment.objects.create(participation=p, phase='immediate', responses={'secret': 'private text'})
        Rating.objects.create(assessment=a, reviewer=self.staff, scores=[2]*5, rationale='Private rationale')
        text = self.client.get('/inquiry/api/study-export/').content.decode()
        self.assertNotIn(str(p.participant_id), text)
        self.publish_fixture()
        text = self.client.get('/inquiry/api/study-export/').content.decode()
        self.assertIn(str(p.participant_id), text); self.assertNotIn('private text', text)
        self.assertNotIn('Private rationale', text); self.assertNotIn('learner', text)

    @override_settings(INQUIRY_STANDALONE=False)
    def test_demo_login_not_available_in_native_deployment(self):
        self.assertEqual(self.client.get('/inquiry/demo/').status_code, 404)

    def test_malformed_json_is_a_client_error(self):
        self.assertEqual(self.client.post('/inquiry/api/consent/', 'not json', content_type='application/json').status_code, 400)
        self.assertEqual(self.post('consent', []).status_code, 422)

    def test_native_timestamp_key_is_preserved(self):
        p = self.join()
        import_history(p, [{'ref': 'Gittin 33a', 'time_stamp': 1700000000}])
        self.assertEqual(int(p.observations.get().occurred_at.timestamp()), 1700000000)

    def test_summary_reports_missing_outcomes(self):
        p = self.join(self.user, 'B')
        p.rehearsal = True
        p.save(update_fields=['rehearsal'])
        result = self.client.get('/inquiry/api/study-summary/').json()
        self.assertEqual(result['conditions']['B']['outcomes']['immediate']['missing'], 1)
        self.assertIsNone(result['conditions']['B']['outcomes']['immediate']['mean_total'])
        self.assertTrue(result['rehearsal_only'])

    def test_native_history_requires_integration_and_confirmation(self):
        self.join()
        self.assertEqual(self.post('native-history', {'confirm': True}).status_code, 422)

    def test_purge_defaults_to_dry_run(self):
        p = self.join()
        event = Observation.objects.create(participation=p, event_id='old', kind='exposure', target='Gittin 33a')
        Observation.objects.filter(pk=event.pk).update(received_at=timezone.now() - timedelta(days=91))
        call_command('purge_inquiry_events', stdout=StringIO())
        self.assertTrue(Observation.objects.exists())
        call_command('purge_inquiry_events', apply=True, stdout=StringIO())
        self.assertFalse(Observation.objects.exists())

    def test_draft_rehearsal_is_not_reclassified_when_release_is_published(self):
        self.post('consent', {'adult': True, 'agree': True})
        p = Participation.objects.get(user=self.staff)
        self.assertTrue(p.rehearsal)
        p.condition = 'C'; p.save()
        a = Assessment.objects.create(participation=p, phase='immediate', responses={})
        Rating.objects.create(assessment=a, reviewer=self.user, scores=[3]*5, rationale='Synthetic test rating')
        self.publish_fixture()
        self.assertNotIn(str(p.participant_id), self.client.get('/inquiry/api/study-export/').content.decode())
        self.assertEqual(self.client.get('/inquiry/api/study-summary/').json()['conditions']['C']['assigned'], 0)

    def test_import_event_identity_conflicts_are_reported(self):
        p = self.join()
        import_history(p, [{'ref': 'Gittin 33a:8', 'event_id': 'same'}])
        result = import_history(p, [{'ref': 'Gittin 33a:9', 'event_id': 'same'}])
        self.assertEqual(len(result['unresolved']), 1)
        self.assertEqual(Observation.objects.get().target, 'Gittin 33a:8')

    def test_review_and_rating_reject_malformed_identifiers(self):
        self.assertEqual(self.post('review', {'type': 'node', 'id': [], 'confirm': True}).status_code, 422)
        self.assertEqual(self.post('rate', {'assessment_id': {}, 'scores': [3]*5}).status_code, 422)

    def test_complete_review_can_publish_and_freeze_the_release(self):
        now = timezone.now()
        Source.objects.all().update(reviewed_by=self.staff, reviewed_at=now, text_hash='a'*64, rights='link_only')
        Node.objects.all().update(reviewed_by=self.staff, reviewed_at=now)
        Edge.objects.all().update(reviewed_by=self.staff, reviewed_at=now)
        self.assertEqual(release_errors(self.release), [])
        self.assertEqual(self.post('publish', {}).status_code, 200)
        self.release.refresh_from_db()
        self.assertEqual(self.release.status, 'published')
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/inquiry/').status_code, 200)
