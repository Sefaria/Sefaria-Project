import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

from sefaria_llm_interface.sheet_scoring import SheetScoringInput, SheetScoringOutput

from sefaria.system.database import db

logger = logging.getLogger(__name__)

LLM_SCORING_ROOT = "llm_scoring"
SHEET_FIELD = f"{LLM_SCORING_ROOT}.sheet"
UPDATED_AT_FIELD = f"{LLM_SCORING_ROOT}.processed_datetime"
CONTENT_HASH_FIELD = f"{LLM_SCORING_ROOT}.content_hash"

KEYS_TO_STORE_IN_DB = (
    "ref_scores",
    "title_interest_level",
    "title_interest_reason",
    "language",
    "creativity_score",
)


def get_scored_content_hash(sheet: dict[str, Any]) -> str:
    """A hash of the parts of the sheet that the LLM scores."""
    # expandedRefs is built from a set, so its order differs between processes
    content = [sheet.get("title"), sorted(sheet.get("expandedRefs") or []), sheet.get("sources")]
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def needs_scoring(sheet: dict[str, Any]) -> bool:
    """True for a public sheet with refs that has no score, or whose content changed since it was scored."""
    if sheet.get("status") != "public" or not sheet.get("expandedRefs"):  # the LLM worker rejects sheets without refs
        return False
    scoring = sheet.get(LLM_SCORING_ROOT) or {}
    if not scoring.get("sheet"):
        return True
    if scoring.get("content_hash"):
        return scoring["content_hash"] != get_scored_content_hash(sheet)
    # Scored before hashes were saved, so compare dates
    if not (sheet.get("dateModified") and scoring.get("processed_datetime")):
        return True
    # save_sheet writes the server's local time, the LLM worker writes UTC
    modified = datetime.fromisoformat(sheet["dateModified"]).astimezone(UTC)
    return modified > datetime.fromisoformat(scoring["processed_datetime"]).replace(tzinfo=UTC)


def _prepare_sheet_payload(result: SheetScoringOutput) -> dict[str, Any]:
    """
    Build the object to store under `llm_scoring.sheet` with ONLY the whitelisted fields.
    Excludes None values.
    """
    payload: dict[str, Any] = {}
    for key in KEYS_TO_STORE_IN_DB:
        val = getattr(result, key, None)
        if val is not None:
            payload[key] = val
    return payload


def save_sheet_scoring_output(result: SheetScoringOutput, content_hash: str | None = None) -> bool:
    """
    Save sheet scoring output under llm_scoring.sheet with a narrow payload.
    `content_hash` is the hash of the content that was sent for scoring, see `needs_scoring`.
    """
    if result.request_status == 0:
        logger.error(getattr(result, "request_status_message", "LLM scoring failed"))
        return False
    sheet_id = result.sheet_id
    try:
        payload = _prepare_sheet_payload(result)
        update_doc = {
            "$set": {
                SHEET_FIELD: payload,
                UPDATED_AT_FIELD: result.processed_datetime,
                CONTENT_HASH_FIELD: content_hash,
            }
        }
        update_result = db.sheets.update_one({"id": int(sheet_id)}, update_doc)
        success = update_result.matched_count > 0

        if success:
            logger.info("Updated %s for sheet with id=%s", SHEET_FIELD, sheet_id)
        else:
            logger.warning("Sheet with id=%s not found in database", sheet_id)

        return success

    except Exception as e:
        logger.exception("Error updating sheet %s: %s", sheet_id, e)
        return False


def make_sheet_scoring_input(sheet_content: dict[str, Any]) -> SheetScoringInput:
    """
    Create SheetScoringInput from sheet content dictionary.
    """
    return SheetScoringInput(
        sheet_id=str(sheet_content["id"]),
        title=sheet_content["title"],
        expanded_refs=sheet_content["expandedRefs"],
        sources=sheet_content["sources"],
    )
