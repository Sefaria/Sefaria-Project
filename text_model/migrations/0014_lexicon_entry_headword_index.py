"""An index for the word lookup of step 4 (domain `lexicon`), chosen from measurements (schema-reference.md section 9,
"Indexes chosen in step 4 (topics, resources, lexicon)", has the before / after numbers):

* `lexicon_entry (lexicon_id, headword)`: `LexiconEntrySet({"$or": [{headword, parent_lexicon}, ...]})`, the entries a
  word form's lookups name (`/api/words`), and `LexiconEntry().load({parent_lexicon, headword})` (dictionary refs,
  `/api/lexicon-entry`). Without it every lookup walks all entries of the lexicon through `lexicon_entry (lexicon_id)`
  (32,512 for Jastrow) and filters the headword.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0013_anchor_structure_ordinal_range_gist"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="lexiconentry",
            index=models.Index(fields=["lexicon", "headword"], name="lexicon_entry_lexicon_headword"),
        ),
    ]
