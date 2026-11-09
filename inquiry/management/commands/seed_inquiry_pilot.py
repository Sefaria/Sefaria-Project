from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from inquiry.models import Edge, Node, Release, Source

QUESTIONS = [
    ('Q01', 'Can a prohibited cancellation still be effective?', 'Separate the restriction on cancellation from the legal effect of an act that violates it.', 'textual', ['S01'], 'A rule about what one may do and a rule about what takes legal effect answer different questions.'),
    ('Q02', 'How does the passage explain the authority it invokes?', 'Follow the move from the cancellation dispute to the framework of betrothal.', 'mechanism', ['S02'], 'First identify which legal act is being discussed: cancellation of a get or the status of betrothal.'),
    ('Q03', 'Why distinguish betrothal by money from betrothal by intercourse?', 'Read the challenge and response without treating the two cases as interchangeable.', 'mechanism', ['S03'], 'The passage tests an explanation against a second form of betrothal. Identify the premise that changes.'),
    ('Q04', 'What changes when we move from the get to kiddushin?', 'Keep the document and the underlying marital bond distinct while reconstructing the argument.', 'mechanism', ['S01', 'S02'], 'A get is a bill of divorce. Kiddushin refers here to betrothal; its annulment is not merely another name for cancelling a document.'),
    ('Q05', 'Which proposition belongs to which named speaker?', 'Map the explicit dispute before comparing the reasoning.', 'textual', ['S01'], 'Write each position separately and attach its attribution. Disagreement is part of the source structure.'),
    ('Q06', 'What is the objection that the next answer must address?', 'Locate the transition from a legal result to a challenge about its explanation.', 'textual', ['S02'], 'Separate the claim being defended, the objection to it and the response offered.'),
    ('Q07', 'What limits should accompany a summary of this passage?', 'Practice explaining the mechanism without turning a local argument into a universal rule.', 'mechanism', ['S02', 'S03'], 'A faithful summary names its setting and source. It does not decide an individual’s marital status.'),
    ('Q08', 'How would you fairly explain both positions to a study partner?', 'Compare competing answers without replacing them with a single consensus statement.', 'textual', ['S01'], 'State each position in a way its proponent could recognize before describing the disagreement.'),
    ('Q09', 'What would establish that a legal idea was used in practice?', 'Distinguish a textual mechanism from evidence of historical frequency.', 'historical', ['S02'], 'A legal discussion establishes a textual position. Evidence of practice requires additional historically appropriate sources.'),
    ('Q10', 'What sources would you seek to investigate later reception?', 'Design a research question about later interpretation while leaving the answer open.', 'historical', ['S02', 'S03'], 'Name what evidence could confirm or challenge a proposed account. Do not fill a gap with a chronology.'),
    ('Q11', 'How can a citation support an argument rather than merely accompany it?', 'Connect a precise passage to the proposition it is offered to support.', 'textual', ['S01', 'S02'], 'A citation identifies a location. Explain which words support the proposition and how.'),
    ('Q12', 'Which unresolved question is the most useful next inquiry?', 'Choose a textual, conceptual or historical direction and explain the evidence it would need.', 'historical', ['S01', 'S02', 'S03'], 'A useful question is bounded enough to investigate and explicit about what is not yet established.'),
]


class Command(BaseCommand):
    help = 'Create the Gittin draft catalog. Never marks content reviewed or overwrites a release.'

    def add_arguments(self, parser):
        parser.add_argument('--demo-user', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        release, created = Release.objects.get_or_create(slug='gittin-v1', defaults={'title': 'Gittin 33a and hafka’at kiddushin'})
        if created:
            for key, segment in [('S01', 8), ('S02', 9), ('S03', 10)]:
                Source.objects.create(release=release, key=key, ref=f'Gittin 33a:{segment}', url=f'https://www.sefaria.org/Gittin.33a.{segment}', rights='pending')
            concepts = []
            for i, title in enumerate(['Cancellation of a get', 'Hafka’at kiddushin', 'Prohibition and legal effect', 'Text and historical practice'], 1):
                concepts.append(Node.objects.create(release=release, key=f'C{i:02}', kind='concept', title=title, order=i))
            goal = Node.objects.create(release=release, key='L01', kind='goal', title='Explain the argument with evidence and limits')
            for i, (key, title, description, tag, sources, bridge) in enumerate(QUESTIONS):
                q = Node.objects.create(release=release, key=key, kind='question', title=title, body=description, tags=[tag], source_keys=sources, bridge=bridge, order=10 + i)
                c = concepts[3 if tag == 'historical' else (1 if tag == 'mechanism' else 2)]
                Edge.objects.create(release=release, subject=q, predicate='uses_concept', object=c, rationale='A proposed concept connection for this inquiry.', source_keys=sources)
                Edge.objects.create(release=release, subject=c, predicate='helpful_before', object=q, rationale='Optional bridge for adult learners; not a universal prerequisite.', source_keys=[])
            q = Node.objects.get(release=release, key='Q01')
            answers = []
            for key, title, attribution, text in [
                ('A01', 'Cancellation remains effective in the attributed position', 'Rabbi Yehuda HaNasi in Gittin 33a', 'The passage attributes a position under which cancellation remains effective despite the restriction. Confirm the exact scope in the source.'),
                ('A02', 'Cancellation is ineffective in the competing attributed position', 'Rabban Shimon ben Gamliel in Gittin 33a', 'The competing attributed position denies the effectiveness of cancellation in this setting. Compare its rationale with the first position.'),
            ]:
                a = Node.objects.create(release=release, key=key, kind='answer', title=title, body=text, attribution=attribution, source_keys=['S01'], order=30)
                answers.append(a)
                Edge.objects.create(release=release, subject=a, predicate='answers', object=q, rationale='Draft representation of an explicitly attributed position.', source_keys=['S01'])
            Edge.objects.create(release=release, subject=answers[1], predicate='challenges', object=answers[0], rationale='Competing positions within the specific cancellation dispute.', source_keys=['S01'])
            Edge.objects.create(release=release, subject=concepts[2], predicate='helpful_before', object=goal, rationale='Distinguishing prohibition from effect supports this learning goal.')
            self.stdout.write('Created 19 draft nodes, 28 draft edges and 3 source locators. Scholarly review and snapshot verification remain required.')
        else:
            self.stdout.write('Catalog already exists; preserved all existing content and review decisions.')
        if options['demo_user']:
            if not getattr(settings, 'INQUIRY_STANDALONE', False):
                raise CommandError('Demo users are available only with inquiry.pilot_settings.')
            user, _ = get_user_model().objects.get_or_create(username='inquiry-local-preview', defaults={'is_staff': True})
            user.set_unusable_password()
            user.save(update_fields=['password'])
            self.stdout.write('Loopback preview: http://127.0.0.1:8765/inquiry/demo/')
