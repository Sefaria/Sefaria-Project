"""
This works as:
    from sefaria.model import *
symbols are then accessed directly as, e.g.:
    get_index("Genesis")
      or
    Version()
      or
    library
"""

# isort: skip_file
# Import order matters here (circular dependencies between submodules); do not let the import sorter reorder.
from . import abstract

# not sure why we have to do this now - it wasn't previously required
from . import (
    history,
    schema,
    text,
    link,
    note,
    layer,
    notification,
    queue,
    lock,
    following,
    blocking,
    user_profile,
    version_state,
    lexicon,
    place,
    timeperiod,
    garden,
    collection,
    topic,
    manuscript,
    guide,
)

from .history import History, HistorySet, log_add, log_delete, log_update, log_text, log_version_metadata, diff_strings
from .schema import (
    deserialize_tree,
    Term,
    TermSet,
    TermScheme,
    TermSchemeSet,
    TitledTreeNode,
    SchemaNode,
    ArrayMapNode,
    JaggedArrayNode,
    NumberedTitledTreeNode,
    NonUniqueTerm,
    NonUniqueTermSet,
)
from .text import library, Index, IndexSet, Version, VersionSet, TextChunk, Ref, merge_texts
from .link import Link, LinkSet, get_link_counts, get_book_link_collection, get_book_category_linkset
from .note import Note, NoteSet
from .layer import Layer, LayerSet
from .notification import Notification, NotificationSet, GlobalNotification, GlobalNotificationSet
from .trend import get_session_traits
from .queue import IndexQueue, IndexQueueSet
from .lock import Lock, LockSet, set_lock, release_lock, check_lock, expire_locks
from .following import FollowRelationship, FollowersSet, FolloweesSet
from .blocking import BlockRelationship, BlockersSet, BlockeesSet
from .user_profile import (
    UserWrapper,
    UserProfile,
    UserHistory,
    UserHistorySet,
    UserLastPlace,
    UserLastPlaceSet,
    annotate_user_list,
)
from .collection import Collection, CollectionSet
from .version_state import VersionState, VersionStateSet, StateNode, refresh_all_states
from .timeperiod import TimePeriod, TimePeriodSet
from .lexicon import (
    Lexicon,
    LexiconEntry,
    LexiconEntrySet,
    Dictionary,
    DictionaryEntry,
    StrongsDictionaryEntry,
    RashiDictionaryEntry,
    JastrowDictionaryEntry,
    KleinDictionaryEntry,
    WordForm,
    WordFormSet,
    LexiconLookupAggregator,
)
from .place import Place, PlaceSet
from .garden import Garden, GardenStop, GardenStopRelation, GardenSet, GardenStopSet, GardenStopRelationSet
from .category import Category, CategorySet
from .passage import Passage, PassageSet
from .linker_dataset_example import LinkerDatasetExample, LinkerDatasetExampleSet
from .linker_editor_history import LinkerEditorHistory, LinkerEditorHistorySet, log_linker_editor_action
from .ref_data import RefData, RefDataSet
from .webpage import WebPage, WebPageSet
from .webpage_text import WebPageText, WebPageTextSet
from .translation_feedback import TranslationFeedback, TranslationFeedbackSet
from .translation_feedback2 import TranslationFeedback2, TranslationFeedback2Set
from .translation_feedback3 import TranslationFeedback3, TranslationFeedback3Set
from .media import Media, MediaSet
from .guide import Guide, GuideSet
from .topic import (
    Topic,
    PersonTopic,
    AuthorTopic,
    IntraTopicLink,
    RefTopicLink,
    TopicLinkType,
    TopicDataSource,
    TopicSet,
    PersonTopicSet,
    AuthorTopicSet,
    TopicLinkTypeSet,
    RefTopicLinkSet,
    IntraTopicLinkSet,
    TopicLinkSetHelper,
)
from .portal import Portal
from .manuscript import Manuscript, ManuscriptSet, ManuscriptPage, ManuscriptPageSet
from .linker.ref_part import RawRef
from .linker.linker import Linker
from . import dependencies

library._build_index_maps()
