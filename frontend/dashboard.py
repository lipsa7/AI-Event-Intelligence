"""
Streamlit research dashboard for the AI Event Intelligence product.

Responsibilities
----------------
- Always expose a new-research entry point so a user can research one topic,
  inspect the result, and immediately start another topic.
- Delegate research execution to the existing research-run / orchestration layer.
- Show RELEASED research reports only; draft/review artifacts stay out of the UI.
- Offer the DecisionAgent as an optional downstream interaction on a selected
  released report.
- Preserve report epistemic structure instead of flattening it into prose.
- Collect explicit report-level and insight-level Like / Dislike signals.
- Collect one optional free-text feedback field without forcing users through
  a long taxonomy of buttons.
- Persist raw user feedback locally so it can be reinterpreted later by an
  LLM-backed UserFeedbackService.
- Emit product telemetry required by product metrics without putting raw
  feedback text into TelemetryService.
- Measure evidence-trail engagement and report views.

Important boundaries
--------------------
- Like / Dislike is a PRODUCT VALUE signal, not factual evidence.
- Written feedback is quality guidance, not grounding evidence.
- Telemetry stores IDs / labels / counts, never raw feedback text.
- ReportService remains the source of truth for released reports.
- The dashboard may initiate a research run, but it does not itself perform
  evidence admission, grounding, red-teaming, policy enforcement, or release.
- This dashboard never authorizes report release.
- DecisionAgent is optional and may operate only on a selected released report.

Local-first identity
--------------------
The default actor identifier is persisted locally in data/ui/local_actor_id.txt.
That is appropriate for the current single-user/local portfolio application.

A multi-user deployment should replace it with authenticated or browser-scoped
identity rather than sharing one local actor ID across users.
"""

from __future__ import annotations

DASHBOARD_VERSION = "research-dashboard-v4.10-terminal-outcome-contract"

import hashlib
import importlib
import inspect
import json
import logging
import os
import sqlite3
import uuid

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

import streamlit as st

from services.report_service import (
    ReportService,
    ReportServiceError,
)
from services.telemetry_service import TelemetryService
from services.user_feedback_service import UserFeedbackService


# v6.20.10: under the configured "event_intelligence" logger so the submitted
# question and depth reach data/logs/system.log.
logger = logging.getLogger("event_intelligence.frontend.dashboard")


REPORT_DB_PATH = "data/reports.sqlite3"
TELEMETRY_DB_PATH = "data/telemetry.sqlite3"
FEEDBACK_DB_PATH = "data/user_feedback.sqlite3"

LOCAL_ACTOR_PATH = Path(
    "data/ui/local_actor_id.txt"
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------


def utc_now_iso() -> str:
    return datetime.now(
        timezone.utc
    ).isoformat()


def clean_text(
    value: Any,
) -> str:
    if value is None:
        return ""

    return " ".join(
        str(value).split()
    ).strip()


def enum_text(
    value: Any,
) -> str:
    return (
        clean_text(value)
        .casefold()
        .replace(
            "-",
            "_",
        )
        .replace(
            " ",
            "_",
        )
    )


def as_list(
    value: Any,
) -> list[Any]:
    if value is None:
        return []

    if isinstance(
        value,
        list,
    ):
        return value

    if isinstance(
        value,
        tuple,
    ):
        return list(
            value
        )

    return [
        value
    ]


def json_safe(
    value: Any,
) -> Any:
    if (
        value is None
        or isinstance(
            value,
            (
                str,
                int,
                float,
                bool,
            ),
        )
    ):
        return value

    if isinstance(
        value,
        Mapping,
    ):
        return {
            str(
                key
            ): json_safe(
                item
            )
            for key, item
            in value.items()
        }

    if isinstance(
        value,
        (
            list,
            tuple,
            set,
        ),
    ):
        return [
            json_safe(
                item
            )
            for item
            in value
        ]

    return str(
        value
    )


def stable_id(
    prefix: str,
    payload: Mapping[
        str,
        Any,
    ],
    length: int = 24,
) -> str:
    raw = json.dumps(
        json_safe(
            payload
        ),
        ensure_ascii=False,
        sort_keys=True,
        separators=(
            ",",
            ":",
        ),
    ).encode(
        "utf-8"
    )

    digest = hashlib.sha256(
        raw
    ).hexdigest()[
        :length
    ].upper()

    return (
        f"{prefix}-{digest}"
    )


# A research run can outlive the page that started it: if the browser
# reconnects mid-run (screen sleep, Wi-Fi blip), Streamlit opens a new page
# session that knows nothing about the run. This marker file, shared by all
# sessions, says a run is in progress so any open page can wait for it.
RESEARCH_RUN_MARKER = Path(__file__).resolve().parent.parent / "data" / "research_run_in_progress.json"
RESEARCH_RUN_LAST_OUTCOME = Path(__file__).resolve().parent.parent / "data" / "research_run_last_outcome.json"
RESEARCH_RUN_MAX_AGE_SECONDS = 2 * 60 * 60


def mark_research_run_started(question: str, depth: str) -> str:
    token = uuid.uuid4().hex
    try:
        RESEARCH_RUN_MARKER.parent.mkdir(parents=True, exist_ok=True)
        RESEARCH_RUN_MARKER.write_text(
            json.dumps({
                "token": token,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "question": question,
                "depth": depth,
            }),
            encoding="utf-8",
        )
    except OSError:
        pass
    return token


def mark_research_run_finished(token: str, outcome: str) -> None:
    try:
        RESEARCH_RUN_LAST_OUTCOME.write_text(
            json.dumps({"finished_at": datetime.now(timezone.utc).isoformat(), "outcome": outcome}),
            encoding="utf-8",
        )
    except OSError:
        pass
    try:
        current = json.loads(RESEARCH_RUN_MARKER.read_text(encoding="utf-8"))
        if current.get("token") == token:
            RESEARCH_RUN_MARKER.unlink()
    except (OSError, ValueError):
        pass


def research_run_in_progress() -> Optional[dict]:
    """The marker of a run still in progress, or None (absent, unreadable,
    or older than RESEARCH_RUN_MAX_AGE_SECONDS: a crashed run's leftover)."""
    try:
        data = json.loads(RESEARCH_RUN_MARKER.read_text(encoding="utf-8"))
        started = datetime.fromisoformat(str(data.get("started_at")))
    except (OSError, ValueError, TypeError):
        return None
    if (datetime.now(timezone.utc) - started).total_seconds() > RESEARCH_RUN_MAX_AGE_SECONDS:
        return None
    return data


def research_run_last_outcome() -> Optional[dict]:
    try:
        return json.loads(RESEARCH_RUN_LAST_OUTCOME.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def report_generated_label(
    report: Mapping[str, Any],
) -> str:
    """When the report was generated, in this computer's local time
    ("2026-10-04 18:35"). Every report has the same research question, so
    the date is what tells them apart."""
    raw = clean_text(report.get("created_at") or report.get("revision_created_at"))
    if not raw:
        return "unknown date"
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return raw[:16].replace("T", " ")


def report_sections(
    report: Mapping[
        str,
        Any,
    ],
) -> Mapping[
    str,
    Any,
]:
    """
    Resolve canonical report sections across both supported persistence shapes.

    Older/structured report revisions may store display sections under
    ``report["sections"]`` or ``report["payload"]["sections"]``.
    The current ResearchOrchestratorService also emits canonical research
    sections directly at the report root, including honest-abstention reports.

    Returning only nested ``sections`` made valid abstention reports appear
    blank in the dashboard even though their event landscape and evidence trail
    were persisted correctly.  This adapter keeps the dashboard read-only while
    accepting both report contracts.
    """
    sections = report.get(
        "sections"
    )

    if isinstance(
        sections,
        Mapping,
    ):
        return dict(
            sections
        )

    payload = report.get(
        "payload"
    )

    if isinstance(
        payload,
        Mapping,
    ):
        sections = payload.get(
            "sections"
        )

        if isinstance(
            sections,
            Mapping,
        ):
            return dict(
                sections
            )

    canonical_keys = (
        "executive_synthesis",
        "event_landscape",
        "connections",
        "what_is_happening_underneath",
        "hidden_insights",
        "second_order_effects",
        "counterevidence_and_alternative_explanations",
        "what_to_watch",
        "evidence_trail",
        "critical_unknowns",
        "grounding_by_insight",
    )

    root_sections = {
        key: report.get(
            key
        )
        for key in canonical_keys
        if key in report
    }

    if not root_sections and isinstance(
        payload,
        Mapping,
    ):
        root_sections = {
            key: payload.get(
                key
            )
            for key in canonical_keys
            if key in payload
        }

    source = (
        report
        if root_sections
        else (
            payload
            if isinstance(
                payload,
                Mapping,
            )
            else {}
        )
    )

    if (
        "what_is_happening_underneath"
        not in root_sections
        and "underlying_dynamics"
        in source
    ):
        root_sections[
            "what_is_happening_underneath"
        ] = source.get(
            "underlying_dynamics"
        )

    if (
        "counterevidence_and_alternative_explanations"
        not in root_sections
        and "counterevidence_and_alternatives"
        in source
    ):
        root_sections[
            "counterevidence_and_alternative_explanations"
        ] = source.get(
            "counterevidence_and_alternatives"
        )

    if (
        "critical_unknowns"
        not in root_sections
        and "uncertainty"
        in source
    ):
        root_sections[
            "critical_unknowns"
        ] = source.get(
            "uncertainty"
        )

    return root_sections


def report_value(
    report: Mapping[
        str,
        Any,
    ],
    key: str,
    default: Any = "",
) -> Any:
    if key in report:
        return report.get(
            key,
            default,
        )

    payload = report.get(
        "payload"
    )

    if (
        isinstance(
            payload,
            Mapping,
        )
        and key in payload
    ):
        return payload.get(
            key,
            default,
        )

    return default


def evidence_ids(
    item: Any,
) -> list[str]:
    """
    Extract only evidence IDs already present
    in the report item.
    """

    if not isinstance(
        item,
        Mapping,
    ):
        return []

    candidate_fields = (
        "evidence_ids",
        "supporting_evidence_ids",
        "counterevidence_ids",
        "counter_signal_ids",
        "references",
    )

    result: list[str] = []
    seen: set[str] = set()

    for field in candidate_fields:
        raw = item.get(
            field,
            [],
        )

        if isinstance(
            raw,
            str,
        ):
            raw = [
                raw
            ]

        if not isinstance(
            raw,
            (
                list,
                tuple,
            ),
        ):
            continue

        for value in raw:
            if isinstance(
                value,
                Mapping,
            ):
                value = (
                    value.get(
                        "evidence_id"
                    )
                    or value.get(
                        "id"
                    )
                    or ""
                )

            normalized = clean_text(
                value
            )

            if (
                normalized
                and normalized not in seen
            ):
                seen.add(
                    normalized
                )
                result.append(
                    normalized
                )

    return result


def item_text(
    item: Any,
) -> str:
    if isinstance(
        item,
        str,
    ):
        return clean_text(
            item
        )

    if not isinstance(
        item,
        Mapping,
    ):
        return clean_text(
            item
        )

    for field in (
        "text",
        "statement",
        "claim",
        "summary",
        "description",
        "insight",
        "development",
        "connection",
        "shift",
        "effect",
        "signal",
        "title",
    ):
        value = item.get(
            field
        )

        if (
            isinstance(
                value,
                str,
            )
            and clean_text(
                value
            )
        ):
            return clean_text(
                value
            )

    return ""


def insight_id_from_item(
    item: Any,
) -> str:
    if not isinstance(
        item,
        Mapping,
    ):
        return ""

    return clean_text(
        item.get(
            "insight_id"
        )
        or item.get(
            "id"
        )
    )


def insight_revision_id_from_item(
    item: Any,
) -> str:
    if not isinstance(
        item,
        Mapping,
    ):
        return ""

    return clean_text(
        item.get(
            "insight_revision_id"
        )
    )


def insight_event_ids(
    item: Any,
) -> list[str]:
    if not isinstance(
        item,
        Mapping,
    ):
        return []

    raw = (
        item.get(
            "event_ids"
        )
        or item.get(
            "source_event_ids"
        )
        or []
    )

    if isinstance(
        raw,
        str,
    ):
        raw = [
            raw
        ]

    if not isinstance(
        raw,
        (
            list,
            tuple,
        ),
    ):
        return []

    result: list[str] = []
    seen: set[str] = set()

    for value in raw:
        text = clean_text(
            value
        )

        if (
            text
            and text not in seen
        ):
            seen.add(
                text
            )
            result.append(
                text
            )

    return result


def insight_has_mechanism(
    item: Any,
) -> bool:
    if not isinstance(
        item,
        Mapping,
    ):
        return False

    explicit = item.get(
        "mechanism_present"
    )

    if isinstance(
        explicit,
        bool,
    ):
        return explicit

    mechanism = item.get(
        "mechanism"
    )

    if isinstance(
        mechanism,
        Mapping,
    ):
        return bool(
            clean_text(
                mechanism.get(
                    "description"
                )
            )
            or mechanism
        )

    return bool(
        clean_text(
            mechanism
        )
    )


def available_insights(
    report: Mapping[
        str,
        Any,
    ],
) -> list[
    dict[
        str,
        Any,
    ]
]:
    hidden = as_list(
        report_sections(
            report
        ).get(
            "hidden_insights"
        )
    )

    output: list[
        dict[
            str,
            Any,
        ]
    ] = []

    for item in hidden:
        insight_id = (
            insight_id_from_item(
                item
            )
        )

        if not insight_id:
            # Do not invent semantic INSIGHT-* IDs in UI.
            continue

        output.append(
            {
                "insight_id": (
                    insight_id
                ),
                "text": (
                    item_text(
                        item
                    )
                ),
            }
        )

    return output


# ---------------------------------------------------------------------------
# Local actor / session identity
# ---------------------------------------------------------------------------


def get_or_create_local_actor_id(
    path: Path = LOCAL_ACTOR_PATH,
) -> str:
    """
    Persistent pseudonymous local actor identity.

    This makes repeat usage / retention measurable
    without requiring an account in the local-first
    version of the product.
    """

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if path.exists():
        try:
            existing = clean_text(
                path.read_text(
                    encoding="utf-8"
                )
            )

            if existing:
                return existing

        except OSError:
            pass

    actor_id = (
        "LOCALUSER-"
        + uuid.uuid4().hex[
            :20
        ].upper()
    )

    try:
        path.write_text(
            actor_id,
            encoding="utf-8",
        )
    except OSError:
        # App still works, but cross-restart retention
        # cannot be measured from the fallback identity.
        pass

    return actor_id


def session_id() -> str:
    if (
        "dashboard_session_id"
        not in st.session_state
    ):
        st.session_state[
            "dashboard_session_id"
        ] = (
            "SESSION-"
            + uuid.uuid4().hex[
                :20
            ].upper()
        )

    return str(
        st.session_state[
            "dashboard_session_id"
        ]
    )


# ---------------------------------------------------------------------------
# Durable raw feedback journal
# ---------------------------------------------------------------------------


class LocalFeedbackJournal:
    """
    Durable local journal for explicit user feedback.

    Raw free-text feedback belongs here, NOT in
    aggregate telemetry.

    interpreted_json stores the current output from
    UserFeedbackService.

    Because raw_feedback is preserved, historical
    feedback can later be reprocessed through an
    LLM-based feedback interpreter.
    """

    def __init__(
        self,
        db_path: str = FEEDBACK_DB_PATH,
    ) -> None:
        self.db_path = (
            clean_text(
                db_path
            )
            or ":memory:"
        )

        if (
            self.db_path
            != ":memory:"
        ):
            Path(
                self.db_path
            ).parent.mkdir(
                parents=True,
                exist_ok=True,
            )

        self._db = sqlite3.connect(
            self.db_path,
            check_same_thread=False,
        )

        self._db.row_factory = (
            sqlite3.Row
        )

        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS user_feedback_events(
                journal_no INTEGER PRIMARY KEY AUTOINCREMENT,
                feedback_id TEXT UNIQUE NOT NULL,
                actor_id TEXT NOT NULL,
                session_id TEXT NOT NULL,

                feedback_scope TEXT NOT NULL,

                report_id TEXT NOT NULL,
                report_revision_id TEXT NOT NULL,
                run_id TEXT NOT NULL,

                insight_id TEXT NOT NULL,
                insight_revision_id TEXT NOT NULL,

                rating_label TEXT NOT NULL,
                rating_numeric INTEGER,

                raw_feedback TEXT NOT NULL,
                interpreted_json TEXT NOT NULL,

                created_at TEXT NOT NULL
            )
            """
        )

        self._db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_feedback_actor_report
            ON user_feedback_events(
                actor_id,
                report_id,
                journal_no
            )
            """
        )

        self._db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_feedback_insight
            ON user_feedback_events(
                actor_id,
                insight_id,
                journal_no
            )
            """
        )

        self._db.commit()

    def append(
        self,
        *,
        feedback_event: Mapping[
            str,
            Any,
        ],
        actor_id: str,
        session_id_value: str,
        report_revision_id: str,
        insight_id: str = "",
        insight_revision_id: str = "",
        rating_label: str = "",
    ) -> dict[
        str,
        Any,
    ]:
        feedback_id = clean_text(
            feedback_event.get(
                "feedback_id"
            )
        )

        if not feedback_id:
            raise ValueError(
                "feedback_event is missing feedback_id"
            )

        rating = feedback_event.get(
            "rating"
        )

        if rating is not None:
            rating = int(
                rating
            )

        record = {
            "feedback_id": (
                feedback_id
            ),
            "actor_id": clean_text(
                actor_id
            ),
            "session_id": clean_text(
                session_id_value
            ),
            "feedback_scope": enum_text(
                feedback_event.get(
                    "feedback_scope"
                )
            ),
            "report_id": clean_text(
                feedback_event.get(
                    "target_report_id"
                )
            ),
            "report_revision_id": clean_text(
                report_revision_id
            ),
            "run_id": clean_text(
                feedback_event.get(
                    "target_run_id"
                )
            ),
            "insight_id": clean_text(
                insight_id
            ),
            "insight_revision_id": clean_text(
                insight_revision_id
            ),
            "rating_label": enum_text(
                rating_label
            ),
            "rating_numeric": (
                rating
            ),
            "raw_feedback": str(
                feedback_event.get(
                    "raw_feedback"
                )
                or ""
            ),
            "interpreted_json": (
                json.dumps(
                    json_safe(
                        dict(
                            feedback_event
                        )
                    ),
                    ensure_ascii=False,
                    sort_keys=True,
                )
            ),
            "created_at": (
                clean_text(
                    feedback_event.get(
                        "recorded_at"
                    )
                )
                or utc_now_iso()
            ),
        }

        self._db.execute(
            """
            INSERT OR IGNORE INTO user_feedback_events(
                feedback_id,
                actor_id,
                session_id,
                feedback_scope,
                report_id,
                report_revision_id,
                run_id,
                insight_id,
                insight_revision_id,
                rating_label,
                rating_numeric,
                raw_feedback,
                interpreted_json,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record[
                    "feedback_id"
                ],
                record[
                    "actor_id"
                ],
                record[
                    "session_id"
                ],
                record[
                    "feedback_scope"
                ],
                record[
                    "report_id"
                ],
                record[
                    "report_revision_id"
                ],
                record[
                    "run_id"
                ],
                record[
                    "insight_id"
                ],
                record[
                    "insight_revision_id"
                ],
                record[
                    "rating_label"
                ],
                record[
                    "rating_numeric"
                ],
                record[
                    "raw_feedback"
                ],
                record[
                    "interpreted_json"
                ],
                record[
                    "created_at"
                ],
            ),
        )

        self._db.commit()

        return record

    def latest_rating(
        self,
        *,
        actor_id: str,
        report_id: str,
        feedback_scope: str,
        insight_id: str = "",
    ) -> str:
        """
        Latest explicit rating wins.

        This allows users to change their mind without
        treating every historical click as the current
        product-value judgement.
        """

        row = self._db.execute(
            """
            SELECT rating_label
            FROM user_feedback_events

            WHERE actor_id=?
              AND report_id=?
              AND feedback_scope=?
              AND insight_id=?
              AND rating_label<>''

            ORDER BY journal_no DESC
            LIMIT 1
            """,
            (
                clean_text(
                    actor_id
                ),
                clean_text(
                    report_id
                ),
                enum_text(
                    feedback_scope
                ),
                clean_text(
                    insight_id
                ),
            ),
        ).fetchone()

        if row is None:
            return ""

        return clean_text(
            row[
                "rating_label"
            ]
        )

    def close(
        self,
    ) -> None:
        self._db.close()


# ---------------------------------------------------------------------------
# Streamlit resources
# ---------------------------------------------------------------------------


@st.cache_resource(
    show_spinner=False
)
def get_report_service(
) -> ReportService:
    return ReportService(
        db_path=REPORT_DB_PATH
    )


@st.cache_resource(
    show_spinner=False
)
def get_telemetry_service(
) -> TelemetryService:
    return TelemetryService(
        db_path=TELEMETRY_DB_PATH
    )


@st.cache_resource(
    show_spinner=False
)
def get_feedback_service(
) -> UserFeedbackService:
    """
    Today:
        deterministic interpretation

    Later:
        inject a local LLM interpreter here.

    Example:

        UserFeedbackService(
            llm_interpreter=my_local_feedback_interpreter
        )

    The UI does not need to change.
    """

    return UserFeedbackService()


@st.cache_resource(
    show_spinner=False
)
def get_feedback_journal(
) -> LocalFeedbackJournal:
    return LocalFeedbackJournal(
        db_path=FEEDBACK_DB_PATH
    )


# ---------------------------------------------------------------------------
# Research-run and optional DecisionAgent integration
# ---------------------------------------------------------------------------


class ResearchRunnerUnavailableError(RuntimeError):
    """Raised when the UI cannot locate a compatible research orchestrator."""


class DecisionAgentUnavailableError(RuntimeError):
    """Raised when the optional DecisionAgent cannot be imported."""


def _missing_required_parameters(
    callable_obj: Any,
    supplied: Mapping[str, Any],
) -> list[str]:
    try:
        signature = inspect.signature(
            callable_obj
        )
    except (
        TypeError,
        ValueError,
    ):
        return []

    missing: list[str] = []

    for name, parameter in signature.parameters.items():
        if name in {
            "self",
            "cls",
        }:
            continue

        if parameter.kind in {
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        }:
            continue

        if (
            parameter.default
            is inspect.Parameter.empty
            and name not in supplied
        ):
            missing.append(
                name
            )

    return missing


def _call_research_callable(
    callable_obj: Any,
    *,
    research_question: str,
    research_depth: str,
) -> Any:
    """
    Call a project research runner without forcing the dashboard to own
    pipeline logic.

    Supported conventional parameter names are intentionally small and
    explicit. If a runner requires more arguments, the UI reports the missing
    contract instead of silently constructing a partial research pipeline.
    """
    try:
        signature = inspect.signature(
            callable_obj
        )
    except (
        TypeError,
        ValueError,
    ):
        return callable_obj(
            research_question,
            research_depth,
        )

    parameters = signature.parameters
    has_var_kwargs = any(
        parameter.kind
        == inspect.Parameter.VAR_KEYWORD
        for parameter
        in parameters.values()
    )

    kwargs: dict[
        str,
        Any,
    ] = {}

    question_names = (
        "research_question",
        "question",
        "topic",
        "query",
    )

    depth_names = (
        "research_depth",
        "depth",
        "profile",
    )

    for name in question_names:
        if name in parameters:
            kwargs[name] = (
                research_question
            )
            break

    for name in depth_names:
        if name in parameters:
            kwargs[name] = (
                research_depth
            )
            break

    if has_var_kwargs:
        kwargs.setdefault(
            "research_question",
            research_question,
        )
        kwargs.setdefault(
            "research_depth",
            research_depth,
        )

    if not any(
        name in kwargs
        for name in question_names
    ):
        positional = [
            parameter
            for parameter
            in parameters.values()
            if parameter.kind
            in {
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            }
            and parameter.name
            not in {
                "self",
                "cls",
            }
        ]

        if positional:
            args = [
                research_question
            ]

            if (
                len(
                    positional
                ) >= 2
                and positional[1].default
                is inspect.Parameter.empty
            ):
                args.append(
                    research_depth
                )

            return callable_obj(
                *args
            )

    missing = (
        _missing_required_parameters(
            callable_obj,
            kwargs,
        )
    )

    if missing:
        raise ResearchRunnerUnavailableError(
            "A research runner was found, but its UI contract "
            "requires additional arguments: "
            + ", ".join(
                missing
            )
            + ". Keep orchestration dependencies inside the runner "
            "and expose run_research(research_question, research_depth)."
        )

    return callable_obj(
        **kwargs
    )


def _research_runner_candidates(
) -> list[
    tuple[
        str,
        str,
    ]
]:
    return [
        (
            "services.research_run_service",
            "ResearchRunService",
        ),
        (
            "services.research_orchestrator",
            "ResearchOrchestrator",
        ),
        (
            "research_run_service",
            "ResearchRunService",
        ),
        (
            "research_orchestrator",
            "ResearchOrchestrator",
        ),
        (
            "orchestrator",
            "ResearchOrchestrator",
        ),
    ]


def _run_research_via_existing_orchestrator(
    *,
    research_question: str,
    research_depth: str,
) -> Any:
    """
    Invoke the canonical project orchestrator directly.

    The project's source of truth is:
        services.research_orchestrator_service.ResearchOrchestratorService

    Do not use speculative module discovery here. If the canonical orchestrator
    cannot be imported or constructed, surface the underlying exception so the
    actual dependency problem is visible.
    """
    question = clean_text(research_question)
    depth = clean_text(research_depth).casefold() or "fast"

    if not question:
        raise ValueError("research_question cannot be empty.")

    if depth not in {"fast", "deep"}:
        raise ValueError(
            "research_depth must be 'fast' or 'deep'. "
            f"Received: {research_depth!r}"
        )

    try:
        module = importlib.import_module(
            "services.research_orchestrator_service"
        )
    except Exception as exc:
        raise ResearchRunnerUnavailableError(
            "Could not import canonical orchestrator "
            "services.research_orchestrator_service: "
            f"{type(exc).__name__}: {exc}"
        ) from exc

    runner_class = getattr(
        module,
        "ResearchOrchestratorService",
        None,
    )

    if runner_class is None:
        raise ResearchRunnerUnavailableError(
            "services.research_orchestrator_service imported, but "
            "ResearchOrchestratorService is missing."
        )

    try:
        runner = runner_class()
    except Exception as exc:
        raise ResearchRunnerUnavailableError(
            "ResearchOrchestratorService constructor failed: "
            f"{type(exc).__name__}: {exc}"
        ) from exc

    run_method = getattr(runner, "run", None)
    if not callable(run_method):
        raise ResearchRunnerUnavailableError(
            "ResearchOrchestratorService exists but has no callable run(...)."
        )

    logger.info(
        "Dashboard research submission | question=%s requested_depth=%s",
        question,
        depth,
    )

    result = run_method(
        topic=question,
        research_depth=depth,
    )

    if isinstance(result, Mapping):
        actual_depth = clean_text(
            result.get("research_depth")
            or result.get("requested_research_depth")
        ).casefold()
        if actual_depth and actual_depth != depth:
            raise ResearchRunnerUnavailableError(
                "Research depth mismatch after orchestrator run: "
                f"requested={depth!r}, returned={actual_depth!r}."
            )

        depth_integrity = result.get("depth_integrity")
        if isinstance(depth_integrity, Mapping):
            if depth == "deep" and not bool(depth_integrity.get("ok")):
                raise ResearchRunnerUnavailableError(
                    "Deep research failed internal depth-integrity checks: "
                    + clean_text(depth_integrity)
                )

    return result

def _extract_report_id_from_run_result(
    value: Any,
) -> str:
    if isinstance(
        value,
        Mapping,
    ):
        direct = clean_text(
            value.get(
                "report_id"
            )
            or value.get(
                "released_report_id"
            )
        )

        if direct:
            return direct

        for key in (
            "terminal_outcome",
            "report",
            "released_report",
            "result",
            "output",
        ):
            nested = value.get(
                key
            )

            nested_id = (
                _extract_report_id_from_run_result(
                    nested
                )
            )

            if nested_id:
                return nested_id

    for attribute in (
        "report_id",
        "released_report_id",
    ):
        candidate = clean_text(
            getattr(
                value,
                attribute,
                "",
            )
        )

        if candidate:
            return candidate

    return ""


@st.cache_resource(
    show_spinner=False
)
def get_decision_agent(
) -> Any:
    candidates = [
        (
            "agents.decision_agent",
            "DecisionAgent",
        ),
        (
            "agents.decision_agent_final",
            "DecisionAgent",
        ),
        (
            "decision_agent",
            "DecisionAgent",
        ),
        (
            "decision_agent_final",
            "DecisionAgent",
        ),
    ]

    errors: list[
        str
    ] = []

    for module_name, class_name in candidates:
        try:
            module = importlib.import_module(
                module_name
            )
            agent_class = getattr(
                module,
                class_name,
            )
            return agent_class()
        except Exception as exc:
            errors.append(
                f"{module_name}: "
                f"{type(exc).__name__}"
            )

    raise DecisionAgentUnavailableError(
        "DecisionAgent could not be imported. Expected it at "
        "agents/decision_agent.py (preferred) or one of the supported fallback "
        "module names."
    )


def _render_decision_list(
    heading: str,
    values: Any,
    *,
    primary_field: str,
) -> None:
    items = as_list(
        values
    )

    if not items:
        return

    st.markdown(
        f"#### {heading}"
    )

    for item in items:
        if isinstance(
            item,
            Mapping,
        ):
            primary = clean_text(
                item.get(
                    primary_field
                )
                or item.get(
                    "statement"
                )
                or item.get(
                    "text"
                )
            )

            if primary:
                st.markdown(
                    f"- {primary}"
                )

            why = clean_text(
                item.get(
                    "why_it_matters"
                )
            )

            action = clean_text(
                item.get(
                    "action_if_observed"
                )
            )

            if why:
                st.caption(
                    "Why it matters: "
                    + why
                )

            if action:
                st.caption(
                    "If observed: "
                    + action
                )

            render_evidence_refs(
                evidence_ids(
                    item
                )
            )
        else:
            text = clean_text(
                item
            )

            if text:
                st.markdown(
                    f"- {text}"
                )


def render_decision_support(
    result: Mapping[
        str,
        Any,
    ],
) -> None:
    assessment = result.get(
        "decision_assessment"
    )

    if isinstance(
        assessment,
        Mapping,
    ):
        st.markdown(
            "#### Decision assessment"
        )

        preferred = clean_text(
            assessment.get(
                "preferred_option_id"
            )
        )

        support = clean_text(
            assessment.get(
                "support_level"
            )
        )

        if preferred:
            st.write(
                "**Preferred option:** "
                + preferred
            )

        if support:
            st.caption(
                "Research support: "
                + support.replace(
                    "_",
                    " ",
                ).title()
            )

        assessment_text = clean_text(
            assessment.get(
                "assessment"
            )
        )

        why = clean_text(
            assessment.get(
                "why"
            )
        )

        if assessment_text:
            st.write(
                assessment_text
            )

        if why:
            st.write(
                "**Why:** "
                + why
            )

        render_evidence_refs(
            evidence_ids(
                assessment
            )
        )

        conditions = as_list(
            assessment.get(
                "conditions_that_would_change_the_assessment"
            )
        )

        if conditions:
            st.write(
                "**What could change the assessment:**"
            )

            for condition in conditions:
                text = clean_text(
                    condition
                )

                if text:
                    st.markdown(
                        f"- {text}"
                    )

        delay_reason = clean_text(
            assessment.get(
                "reason_to_delay_or_pilot"
            )
        )

        if delay_reason:
            st.info(
                "Reason to delay or pilot: "
                + delay_reason
            )

    options = as_list(
        result.get(
            "options"
        )
    )

    if options:
        st.markdown(
            "#### Options"
        )

        for index, option in enumerate(
            options,
            start=1,
        ):
            if not isinstance(
                option,
                Mapping,
            ):
                continue

            option_id = clean_text(
                option.get(
                    "option_id"
                )
            )

            option_name = clean_text(
                option.get(
                    "option"
                )
                or option.get(
                    "description"
                )
            )

            label = (
                f"{option_id} — {option_name}"
                if option_id
                and option_name
                else option_name
                or option_id
                or f"Option {index}"
            )

            with st.expander(
                label
            ):
                description = clean_text(
                    option.get(
                        "description"
                    )
                )

                if (
                    description
                    and description
                    != option_name
                ):
                    st.write(
                        description
                    )

                fit = clean_text(
                    option.get(
                        "fit_summary"
                    )
                )

                if fit:
                    st.write(
                        "**Fit:** "
                        + fit
                    )

                reversibility = clean_text(
                    option.get(
                        "reversibility"
                    )
                )

                if reversibility:
                    st.caption(
                        "Reversibility: "
                        + reversibility.title()
                    )

                for section_name, key in (
                    (
                        "Advantages",
                        "advantages",
                    ),
                    (
                        "Risks",
                        "risks",
                    ),
                    (
                        "Trade-offs",
                        "trade_offs",
                    ),
                    (
                        "Dependencies",
                        "dependencies",
                    ),
                    (
                        "Unknowns",
                        "unknowns",
                    ),
                ):
                    section_values = as_list(
                        option.get(
                            key
                        )
                    )

                    if not section_values:
                        continue

                    st.write(
                        f"**{section_name}:**"
                    )

                    for section_item in section_values:
                        if isinstance(
                            section_item,
                            Mapping,
                        ):
                            text = clean_text(
                                section_item.get(
                                    "statement"
                                )
                                or section_item.get(
                                    "text"
                                )
                            )
                        else:
                            text = clean_text(
                                section_item
                            )

                        if text:
                            st.markdown(
                                f"- {text}"
                            )

                        if isinstance(
                            section_item,
                            Mapping,
                        ):
                            render_evidence_refs(
                                evidence_ids(
                                    section_item
                                )
                            )

    _render_decision_list(
        "Decision tensions",
        result.get(
            "decision_tensions"
        ),
        primary_field="tension",
    )

    _render_decision_list(
        "Decision triggers",
        result.get(
            "decision_triggers"
        ),
        primary_field="signal",
    )

    _render_decision_list(
        "Information to gather",
        result.get(
            "information_to_gather"
        ),
        primary_field="question",
    )


def render_decision_agent_panel(
    *,
    report: Mapping[
        str,
        Any,
    ],
) -> None:
    report_id = clean_text(
        report.get(
            "report_id"
        )
    )

    st.divider()
    st.subheader(
        "Optional Decision Agent"
    )

    st.caption(
        "Ask a decision-specific question using only this selected released "
        "research report and your question. This does not run new research or "
        "add external evidence."
    )

    form_key = (
        "decision_agent_form::"
        + report_id
    )

    with st.form(
        key=form_key,
        clear_on_submit=False,
    ):
        decision_question = st.text_area(
            "What decision do you want help with?",
            placeholder=(
                "For example: Given this research, should an Indian "
                "data-centre operator accelerate capacity expansion over "
                "the next two years?"
            ),
            height=110,
            key=(
                "decision_question::"
                + report_id
            ),
        )

        ask_decision_agent = (
            st.form_submit_button(
                "Ask Decision Agent"
            )
        )

    result_key = (
        "decision_result::"
        + report_id
    )

    if ask_decision_agent:
        question = clean_text(
            decision_question
        )

        if not question:
            st.warning(
                "Enter a decision question first."
            )
        else:
            try:
                agent = get_decision_agent()

                with st.spinner(
                    "Applying the Decision Agent to this released report..."
                ):
                    result = agent.analyze(
                        research_report=dict(
                            report
                        ),
                        decision_context=question,
                    )

            except DecisionAgentUnavailableError as exc:
                st.error(
                    clean_text(
                        exc
                    )
                )

            except Exception as exc:
                st.error(
                    "Decision Agent failed: "
                    + type(
                        exc
                    ).__name__
                    + ": "
                    + clean_text(
                        exc
                    )
                )

            else:
                if isinstance(
                    result,
                    Mapping,
                ):
                    st.session_state[
                        result_key
                    ] = dict(
                        result
                    )
                else:
                    st.session_state[
                        result_key
                    ] = {
                        "decision_assessment": {
                            "assessment": clean_text(
                                result
                            )
                        }
                    }

    saved_result = st.session_state.get(
        result_key
    )

    if isinstance(
        saved_result,
        Mapping,
    ):
        render_decision_support(
            saved_result
        )


# ---------------------------------------------------------------------------
# Telemetry
# ---------------------------------------------------------------------------


def ui_telemetry_event_id(
    *,
    event_type: str,
    actor_id: str,
    session_id_value: str,
    report_id: str,
    report_revision_id: str,
    semantic_key: str = "",
) -> str:
    return stable_id(
        "TELEMUI",
        {
            "dashboard_version": (
                DASHBOARD_VERSION
            ),
            "event_type": enum_text(
                event_type
            ),
            "actor_id": (
                actor_id
            ),
            "session_id": (
                session_id_value
            ),
            "report_id": (
                report_id
            ),
            "report_revision_id": (
                report_revision_id
            ),
            "semantic_key": (
                semantic_key
            ),
        },
    )


def record_ui_event(
    telemetry: TelemetryService,
    *,
    event_type: str,
    report: Mapping[
        str,
        Any,
    ],
    actor_id: str,
    session_id_value: str,
    dimensions: Optional[
        Mapping[
            str,
            Any,
        ]
    ] = None,
    semantic_key: str = "",
    once_per_session: bool = False,
) -> None:
    report_id = clean_text(
        report.get(
            "report_id"
        )
    )

    revision_id = clean_text(
        report.get(
            "report_revision_id"
        )
    )

    run_id = (
        clean_text(
            report_value(
                report,
                "run_id",
            )
        )
        or report_id
        or "UI"
    )

    event_id = (
        ui_telemetry_event_id(
            event_type=event_type,
            actor_id=actor_id,
            session_id_value=(
                session_id_value
            ),
            report_id=report_id,
            report_revision_id=(
                revision_id
            ),
            semantic_key=(
                semantic_key
            ),
        )
    )

    state_key = (
        f"telemetry_once::{event_id}"
    )

    if (
        once_per_session
        and st.session_state.get(
            state_key
        )
    ):
        return

    payload = {
        "dashboard_version": (
            DASHBOARD_VERSION
        ),
        "actor_id": (
            actor_id
        ),
        "session_id": (
            session_id_value
        ),
        "report_id": (
            report_id
        ),
        "report_revision_id": (
            revision_id
        ),
        **dict(
            dimensions
            or {}
        ),
    }

    try:
        telemetry.record_event(
            run_id=run_id,
            stage="product_ui",
            event_type=event_type,
            dimensions=payload,
            event_id=event_id,
        )

    except Exception as exc:
        # Duplicate deterministic impressions are harmless.
        # Other telemetry problems should not break report use.
        if (
            "UNIQUE"
            not in str(
                exc
            ).upper()
        ):
            st.sidebar.warning(
                "Telemetry warning: "
                + clean_text(
                    exc
                )
            )

    else:
        if once_per_session:
            st.session_state[
                state_key
            ] = True


# ---------------------------------------------------------------------------
# Feedback submission
# ---------------------------------------------------------------------------


def submit_feedback_event(
    *,
    report: Mapping[
        str,
        Any,
    ],
    actor_id: str,
    session_id_value: str,
    feedback_service: UserFeedbackService,
    feedback_journal: LocalFeedbackJournal,
    telemetry: TelemetryService,
    feedback_scope: str,
    feedback_text: str = "",
    rating_label: str = "",
    insight_item: Optional[
        Mapping[
            str,
            Any,
        ]
    ] = None,
) -> dict[
    str,
    Any,
]:
    report_id = clean_text(
        report.get(
            "report_id"
        )
    )

    report_revision_id = (
        clean_text(
            report.get(
                "report_revision_id"
            )
        )
    )

    run_id = clean_text(
        report_value(
            report,
            "run_id",
        )
    )

    insight_id = (
        insight_id_from_item(
            insight_item
            or {}
        )
    )

    insight_revision_id = (
        insight_revision_id_from_item(
            insight_item
            or {}
        )
    )

    rating_label = enum_text(
        rating_label
    )

    if rating_label not in {
        "",
        "like",
        "dislike",
    }:
        raise ValueError(
            "rating_label must be "
            "like/dislike/empty"
        )

    # UserFeedbackService currently accepts 1–5.
    # UI remains intentionally binary/simple.
    rating_numeric: Optional[
        int
    ]

    if rating_label == "like":
        rating_numeric = 5

    elif rating_label == "dislike":
        rating_numeric = 1

    else:
        rating_numeric = None

    target_ids = (
        [
            insight_id
        ]
        if insight_id
        else []
    )

    feedback_event = (
        feedback_service.interpret(
            feedback_text,
            feedback_scope=(
                feedback_scope
            ),
            report_id=report_id,
            run_id=run_id,
            target_insight_ids=(
                target_ids
            ),
            available_insights=(
                available_insights(
                    report
                )
            ),
            rating=rating_numeric,
            event_nonce=(
                uuid.uuid4().hex
            ),
        )
    )

    # Raw text is persisted here.
    feedback_journal.append(
        feedback_event=(
            feedback_event
        ),
        actor_id=actor_id,
        session_id_value=(
            session_id_value
        ),
        report_revision_id=(
            report_revision_id
        ),
        insight_id=insight_id,
        insight_revision_id=(
            insight_revision_id
        ),
        rating_label=(
            rating_label
        ),
    )

    if (
        feedback_scope
        == "insight"
    ):
        telemetry_event_type = (
            "insight_feedback"
        )

    elif rating_label:
        telemetry_event_type = (
            "report_feedback"
        )

    else:
        telemetry_event_type = (
            "feedback_submitted"
        )

    telemetry_dimensions = {
        "feedback_id": clean_text(
            feedback_event.get(
                "feedback_id"
            )
        ),
        "feedback_scope": enum_text(
            feedback_scope
        ),
        "insight_id": (
            insight_id
        ),
        "insight_revision_id": (
            insight_revision_id
        ),
        "rating_label": (
            rating_label
        ),
        "useful": (
            True
            if rating_label
            == "like"
            else (
                False
                if rating_label
                == "dislike"
                else None
            )
        ),
        "sentiment": clean_text(
            feedback_event.get(
                "sentiment"
            )
        ),
        "feedback_types": list(
            feedback_event.get(
                "feedback_types"
            )
            or []
        ),

        # Only metadata about written feedback.
        # Never raw text.
        "feedback_text_length": len(
            feedback_text
        ),
    }

    record_ui_event(
        telemetry,
        event_type=(
            telemetry_event_type
        ),
        report=report,
        actor_id=actor_id,
        session_id_value=(
            session_id_value
        ),
        dimensions=(
            telemetry_dimensions
        ),
        semantic_key=clean_text(
            feedback_event.get(
                "feedback_id"
            )
        ),
        once_per_session=False,
    )

    return feedback_event


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------


def render_evidence_refs(
    ids: Iterable[str],
) -> None:
    values = [
        clean_text(
            value
        )
        for value in ids
        if clean_text(
            value
        )
    ]

    if values:
        st.caption(
            "Evidence: "
            + " · ".join(
                f"`{value}`"
                for value in values
            )
        )


def render_structured_item(
    item: Any,
    *,
    numbered: bool = False,
    index: int | None = None,
) -> None:
    if isinstance(
        item,
        str,
    ):
        text = clean_text(
            item
        )

        if text:
            if (
                numbered
                and index
                is not None
            ):
                st.markdown(
                    f"**{index}.** {text}"
                )
            else:
                st.markdown(
                    f"- {text}"
                )

        return

    if not isinstance(
        item,
        Mapping,
    ):
        text = clean_text(
            item
        )

        if text:
            st.write(
                text
            )

        return

    text = item_text(
        item
    )

    if text:
        if (
            numbered
            and index
            is not None
        ):
            st.markdown(
                f"**{index}. {text}**"
            )
        else:
            st.markdown(
                f"**{text}**"
            )

    metadata_parts: list[
        str
    ] = []

    epistemic_type = clean_text(
        item.get(
            "epistemic_type"
        )
        or item.get(
            "insight_type"
        )
    )

    support_level = clean_text(
        item.get(
            "support_level"
        )
        or item.get(
            "epistemic_status"
        )
    )

    prospective_status = (
        clean_text(
            item.get(
                "prospective_status"
            )
        )
    )

    if epistemic_type:
        metadata_parts.append(
            "Type: "
            + epistemic_type
            .replace(
                "_",
                " ",
            )
            .title()
        )

    if support_level:
        metadata_parts.append(
            "Support: "
            + support_level
            .replace(
                "_",
                " ",
            )
            .title()
        )

    if prospective_status:
        metadata_parts.append(
            "Prospective status: "
            + prospective_status
            .replace(
                "_",
                " ",
            )
            .title()
        )

    if metadata_parts:
        st.caption(
            " · ".join(
                metadata_parts
            )
        )

    mechanism = item.get(
        "mechanism"
    )

    if isinstance(
        mechanism,
        Mapping,
    ):
        mechanism_text = (
            clean_text(
                mechanism.get(
                    "description"
                )
                or mechanism.get(
                    "text"
                )
            )
        )
    else:
        mechanism_text = (
            clean_text(
                mechanism
            )
        )

    if (
        mechanism_text
        and mechanism_text
        != text
    ):
        st.write(
            "**Mechanism:** "
            + mechanism_text
        )

    structural_change = (
        clean_text(
            item.get(
                "structural_change"
            )
        )
    )

    if structural_change:
        st.write(
            "**Structural change:** "
            + structural_change
        )

    second_order = clean_text(
        item.get(
            "second_order_effect"
        )
        or item.get(
            "second_order_implication"
        )
    )

    if second_order:
        st.write(
            "**Second-order effect:** "
            + second_order
        )

    counter_signals = (
        item.get(
            "counter_signals"
        )
        or item.get(
            "counterevidence"
        )
        or item.get(
            "counterevidence_ids"
        )
    )

    if counter_signals:
        st.write(
            "**Counterevidence / "
            "counter-signal:**"
        )

        for counter in as_list(
            counter_signals
        ):
            text_value = (
                item_text(
                    counter
                )
                or clean_text(
                    counter
                )
            )

            if text_value:
                st.markdown(
                    f"- {text_value}"
                )

    unknowns = (
        item.get(
            "critical_unknowns"
        )
        or item.get(
            "unknowns"
        )
    )

    if unknowns:
        st.write(
            "**Critical unknowns:**"
        )

        for unknown in as_list(
            unknowns
        ):
            text_value = (
                item_text(
                    unknown
                )
                or clean_text(
                    unknown
                )
            )

            if text_value:
                st.markdown(
                    f"- {text_value}"
                )

    render_evidence_refs(
        evidence_ids(
            item
        )
    )


def render_item_list(
    items: Any,
    *,
    empty_message: str,
) -> None:
    values = as_list(
        items
    )

    if not values:
        st.caption(
            empty_message
        )
        return

    for index, item in enumerate(
        values,
        start=1,
    ):
        with st.container(
            border=True
        ):
            render_structured_item(
                item,
                numbered=True,
                index=index,
            )


# ---------------------------------------------------------------------------
# Insight feedback
# ---------------------------------------------------------------------------


def render_insight_feedback_controls(
    *,
    report: Mapping[
        str,
        Any,
    ],
    insight_item: Mapping[
        str,
        Any,
    ],
    actor_id: str,
    session_id_value: str,
    feedback_service: UserFeedbackService,
    feedback_journal: LocalFeedbackJournal,
    telemetry: TelemetryService,
) -> None:
    insight_id = (
        insight_id_from_item(
            insight_item
        )
    )

    if not insight_id:
        # Final report contract should contain INSIGHT-*.
        # Do not invent IDs in UI.
        return

    # Impression is recorded only once per session.
    record_ui_event(
        telemetry,
        event_type="insight_shown",
        report=report,
        actor_id=actor_id,
        session_id_value=(
            session_id_value
        ),
        dimensions={
            "insight_id": (
                insight_id
            ),
            "insight_revision_id": (
                insight_revision_id_from_item(
                    insight_item
                )
            ),
            "event_ids": (
                insight_event_ids(
                    insight_item
                )
            ),
            "mechanism_present": (
                insight_has_mechanism(
                    insight_item
                )
            ),

            # This is system placement/classification,
            # not user judgement.
            "non_obvious": True,
        },
        semantic_key=insight_id,
        once_per_session=True,
    )

    report_id = clean_text(
        report.get(
            "report_id"
        )
    )

    latest = (
        feedback_journal
        .latest_rating(
            actor_id=actor_id,
            report_id=report_id,
            feedback_scope=(
                "insight"
            ),
            insight_id=insight_id,
        )
    )

    (
        col_like,
        col_dislike,
        col_status,
    ) = st.columns(
        [
            1,
            1,
            5,
        ]
    )

    with col_like:
        if st.button(
            "👍",
            key=(
                "insight_like::"
                f"{report_id}::"
                f"{insight_id}"
            ),
        ):
            submit_feedback_event(
                report=report,
                actor_id=actor_id,
                session_id_value=(
                    session_id_value
                ),
                feedback_service=(
                    feedback_service
                ),
                feedback_journal=(
                    feedback_journal
                ),
                telemetry=(
                    telemetry
                ),
                feedback_scope=(
                    "insight"
                ),
                rating_label="like",
                insight_item=(
                    insight_item
                ),
            )

            st.rerun()

    with col_dislike:
        if st.button(
            "👎",
            key=(
                "insight_dislike::"
                f"{report_id}::"
                f"{insight_id}"
            ),
        ):
            submit_feedback_event(
                report=report,
                actor_id=actor_id,
                session_id_value=(
                    session_id_value
                ),
                feedback_service=(
                    feedback_service
                ),
                feedback_journal=(
                    feedback_journal
                ),
                telemetry=(
                    telemetry
                ),
                feedback_scope=(
                    "insight"
                ),
                rating_label=(
                    "dislike"
                ),
                insight_item=(
                    insight_item
                ),
            )

            st.rerun()

    with col_status:
        if latest == "like":
            st.caption(
                "You marked this insight useful."
            )

        elif latest == "dislike":
            st.caption(
                "You marked this insight not useful."
            )

        else:
            st.caption(
                "Was this insight useful?"
            )


def key_assumption_lines(item: Mapping[str, Any]) -> tuple[str, list[str]]:
    """(confidence line, assumption texts) for a released insight (v6.21)."""
    confidence = item.get("analytic_confidence") if isinstance(item.get("analytic_confidence"), Mapping) else {}
    level = clean_text(confidence.get("level"))
    line = ""
    if level:
        line = f"**Confidence: {level}.** " + clean_text(confidence.get("basis"))
    assumptions = [clean_text(a.get("text") if isinstance(a, Mapping) else a)
                   for a in as_list(item.get("key_assumptions"))]
    return line, [a for a in assumptions if a]


def actor_moves_markdown(section: Mapping[str, Any]) -> list[str]:
    """v6.27: per actor - situation, leverage, rules and incentives, next steps (with sources)."""
    lines: list[str] = []
    refs = section.get("sources") if isinstance(section.get("sources"), Mapping) else {}

    def expert_cites(item: Mapping[str, Any]) -> str:
        out = []
        for source in as_list(item.get("expert_sources")):
            if not isinstance(source, Mapping):
                continue
            ref = refs.get(clean_text(source.get("source_id"))) if isinstance(refs, Mapping) else None
            ref = ref if isinstance(ref, Mapping) else {}
            label = (_markdown_safe(source.get("publisher") or ref.get("publisher") or ref.get("title"))
                     or "expert view")
            if clean_text(source.get("credibility")):
                label += ", " + _markdown_safe(source.get("credibility"))
            url = clean_text(source.get("url") or ref.get("url"))
            out.append(f"[{label}]({url})" if url.startswith(("http://", "https://")) else label)
        return (" " + ", ".join(out)) if out else " (source not linked)"

    def cites(item: Mapping[str, Any]) -> str:
        out = []
        for source in as_list(item.get("sources")):
            if not isinstance(source, Mapping):
                continue
            ref = refs.get(clean_text(source.get("source_id"))) if isinstance(refs, Mapping) else None
            url = clean_text((ref or {}).get("url")) if isinstance(ref, Mapping) else ""
            label = clean_text(source.get("fact_id"))
            out.append(f"[{label}]({url})" if url.startswith(("http://", "https://")) else label)
        return (" (" + ", ".join(out) + ")") if out else ""

    power_names = {"scale_economies": "scale economies", "network_economies": "network effects",
                   "counter_positioning": "counter-positioning", "switching_costs": "switching costs",
                   "branding": "brand", "cornered_resource": "cornered resource", "process_power": "process power",
                   "asymmetry": "asymmetry"}
    basis_names = {"precedent": "Precedent", "leverage": "Leverage", "incentive": "Rules & incentives"}

    def backing(item: Mapping[str, Any]) -> str:
        """actor-strategy v5: how the sources back an item (facts vs judgment, ICD 203)."""
        text = clean_text(item.get("backing"))
        return f" *[{_markdown_safe(text)}]*" if text and not text.startswith("stated") else ""

    for actor in as_list(section.get("actors")):
        if not isinstance(actor, Mapping):
            continue
        lines.append(f"##### {_markdown_safe(actor.get('actor'))}")
        crux = actor.get("crux") if isinstance(actor.get("crux"), Mapping) else {}
        if clean_text(crux.get("text")):
            lines.append("**The crux:** " + _markdown_safe(crux.get("text")) + backing(crux) + cites(crux))
        for item in as_list(actor.get("situation")):
            if isinstance(item, Mapping):
                lines.append("- " + _markdown_safe(item.get("text")) + cites(item))
        for power in as_list(actor.get("powers")):
            if isinstance(power, Mapping):
                kind = power_names.get(clean_text(power.get("power")), clean_text(power.get("power")))
                lines.append(f"**Leverage ({kind}):** {_markdown_safe(power.get('holder'))} - "
                             f"{_markdown_safe(power.get('benefit'))}"
                             + (f"; others can't match it because {_markdown_safe(power.get('barrier'))}"
                                if clean_text(power.get("barrier")) else "") + backing(power) + cites(power))
        if not as_list(actor.get("powers")):
            leverage = actor.get("leverage") if isinstance(actor.get("leverage"), Mapping) else {}
            if clean_text(leverage.get("text")):
                lines.append("**Leverage:** " + _markdown_safe(leverage.get("text")) + cites(leverage))
        for item in as_list(actor.get("rules_and_incentives")):
            if isinstance(item, Mapping):
                lines.append("**Rule / incentive:** " + _markdown_safe(item.get("text")) + backing(item) + cites(item))
        for other in as_list(actor.get("others")):
            if isinstance(other, Mapping):
                # v6.36.5: a prediction anchored in what the player has already done, or labelled a guess.
                record = clean_text(other.get("track_record"))
                basis_note = (f" *(it has done this before: {_markdown_safe(record)})*" if record
                              else " *(a guess: no past behaviour in the sources backs it)*"
                              if other.get("guess") else "")
                lines.append(f"**{_markdown_safe(other.get('actor'))} is likely to:** "
                             f"{_markdown_safe(other.get('likely_move'))}" + basis_note + backing(other) + cites(other))
        choice = actor.get("choice") if isinstance(actor.get("choice"), Mapping) else {}
        if clean_text(choice.get("move")):
            basis = basis_names.get(clean_text(choice.get("basis")), "")
            lines.append(f"**Best move (analysis):** {_markdown_safe(choice.get('move'))}"
                         + (f" *({basis})*" if basis else "") + backing(choice) + cites(choice))
            if as_list(choice.get("expert_sources")):
                lines.append("   - Experts or organisations also argue this:" + expert_cites(choice))
            if clean_text(choice.get("trade_off")):
                lines.append(f"   - Trade-off: {_markdown_safe(choice.get('trade_off'))}")
            if clean_text(choice.get("why_now")):
                lines.append(f"   - Why now: {_markdown_safe(choice.get('why_now'))}")
            if clean_text(choice.get("likelihood")):
                lines.append(f"   - Likely to succeed: {_markdown_safe(choice.get('likelihood'))}"
                             + (f" (confidence {_markdown_safe(choice.get('confidence'))}"
                                + (f": {_markdown_safe(choice.get('confidence_basis'))}"
                                   if clean_text(choice.get("confidence_basis")) else "") + ")"
                                if clean_text(choice.get("confidence")) else ""))
        if clean_text(actor.get("unfashionable_case")):
            lines.append("*Case for the unfashionable option (weighed before choosing):* "
                         + _markdown_safe(actor.get("unfashionable_case")))
        rejected = [r for r in as_list(actor.get("rejected")) if isinstance(r, Mapping)]
        if rejected:
            lines.append("**Considered and rejected:** " + "; ".join(
                f"{_markdown_safe(r.get('move'))} - {_markdown_safe(r.get('why_not'))}" for r in rejected[:3]))
        conditions = [c for c in as_list(actor.get("must_be_true")) if isinstance(c, Mapping)]
        if conditions:
            lines.append("**What would have to be true:**")
            for cond in conditions:
                mark = "true now" if clean_text(cond.get("status")) == "true_now" else "not yet - watch for it"
                lines.append(f"   - {_markdown_safe(cond.get('condition'))} *({mark})*" + cites(cond))
        moves_list = [m for m in as_list(actor.get("moves")) if isinstance(m, Mapping)]
        if moves_list:
            lines.append("**Actions that carry it out:**")
        for n, move in enumerate(moves_list, start=1):
            basis = basis_names.get(clean_text(move.get("basis")), "")
            lines.append(f"{n}. **{_markdown_safe(move.get('move'))}**" + (f" *({basis})*" if basis else "")
                         + f" - {_markdown_safe(move.get('why_it_benefits'))}" + backing(move) + cites(move))
            if as_list(move.get("expert_sources")):
                lines.append("   - Experts or organisations also argue this:" + expert_cites(move))
            if clean_text(move.get("risk")):
                lines.append(f"   - Risk: {_markdown_safe(move.get('risk'))}")
            if clean_text(move.get("watch_for")):
                lines.append(f"   - Watch for: {_markdown_safe(move.get('watch_for'))}")
        expected = [m for m in as_list(actor.get("expected_moves")) if isinstance(m, Mapping)]
        if expected:
            # v6.30.2: still backed by the sources, so shown with its citations.
            lines.append("**Also backed by the sources, but widely expected (headline readers already expect these):**")
            for m in expected[:3]:
                lines.append(f"   - {_markdown_safe(m.get('move'))}" + cites(m))
    return lines


def render_actor_moves(sections: Mapping[str, Any]) -> None:
    section = sections.get("actor_moves") if isinstance(sections, Mapping) else None
    if not isinstance(section, Mapping):
        return
    st.markdown("#### What each actor should do next")
    focus = section.get("focus_organisation") if isinstance(section.get("focus_organisation"), Mapping) else {}
    if clean_text(focus.get("name")):
        how = "chosen by you" if clean_text(focus.get("chosen_by")) == "user" else "picked: the organisation this news involves most"
        research = focus.get("research") if isinstance(focus.get("research"), Mapping) else {}
        extra = (f"; {research.get('records', 0)} extra facts found by targeted research on it"
                 if research.get("records") else "")
        st.markdown(f"**Advising:** {_markdown_safe(focus.get('name'))} ({how}{extra})")
    lines = actor_moves_markdown(section)
    if lines:
        st.caption("For each main actor: its situation, leverage and the rules or incentives in the sources, and the "
                   "next steps they make advantageous. Every fact is checked against its source; the steps are analysis.")
        st.markdown("\n".join(lines))
    else:
        st.caption("No next step passed its evidence checks this run.")


def expert_commentary_lines(briefing: Mapping[str, Any]) -> list[str]:
    """v6.22: published expert analysis, quoted with its source and date."""
    lines = []
    for item in as_list(briefing.get("expert_commentary")):
        if not isinstance(item, Mapping) or not clean_text(item.get("text")):
            continue
        url = clean_text(item.get("source_url"))
        date = clean_text(item.get("published_at"))
        tail = (f" ({date})" if date else "") + (f" [source]({url})" if url.startswith(("http://", "https://")) else "")
        rating = clean_text(item.get("credibility"))  # v6.30.3: source credibility label
        tail += f" *({_markdown_safe(rating)})*" if rating else ""
        lines.append("- \u201c" + _markdown_safe(item.get("text")) + "\u201d" + tail)
    return lines


def render_expert_commentary(briefing: Mapping[str, Any]) -> None:
    lines = expert_commentary_lines(briefing)
    if lines:
        st.markdown("#### What experts are already saying")
        st.caption("Published analysis of these developments, quoted, with how credible each source is. "
                   "Social media and user-generated pages are never used; views from unrated sites are labelled "
                   "and never count as expert backing.")
        for line in lines:
            st.markdown(line)


def citation_sources(citations: Any) -> dict[str, Mapping[str, Any]]:
    """v6.30.2: citations that carry their own url/publisher, as a source map for _briefing_meta."""
    out = {}
    for c in as_list(citations):
        if isinstance(c, Mapping) and clean_text(c.get("source_id")):
            rating = clean_text(c.get("credibility"))  # v6.30.3: e.g. "csis.org, research institution"
            out[clean_text(c.get("source_id"))] = dict(c, publisher=", ".join(
                x for x in (clean_text(c.get("publisher")), rating) if x))
    return out


def source_backed_line(backed: Mapping[str, Any]) -> str:
    """v6.30.2: an insight backed by its sources that they, or published experts, already state."""
    reasons = " ".join(as_list(backed.get("reasons")))
    who = ("Published expert or organisation analysis already argues this" if "expert" in reasons
           else "Explanatory finding: it explains what the sources show rather than revealing a hidden move"
           if "explanatory" in reasons else "Its sources already state or imply this")
    cites = _briefing_meta(backed.get("expert_citations"), citation_sources(backed.get("expert_citations")))
    return f"**Backed by its sources:** {who}" + (f" ({cites})." if cites else ".") + \
        " Shown because the evidence supports it; see the evidence table for every citation."


ROUTE_NOTES = {  # v6.21.8
    "constraint": ("**How this was derived:** a cited rule, deadline, dependency or number, applied to this "
                   "development; the development's own reports do not say this."),
    "cross_development": ("**How this was derived:** it follows from combining different developments; "
                          "no single one of them says this."),
}
FRONTIER_NOTE = ("Checked against published expert analysis of these developments "  # v6.22
                 "({n} quoted passages): not already said there.")


def evidence_table_markdown(table: Mapping[str, Any]) -> tuple[str, list[str], list[str]]:
    """v6.23: (summary line, claim rows as markdown, against lines) for a released insight."""
    summary = table.get("summary") if isinstance(table.get("summary"), Mapping) else {}
    line = ""
    if summary:
        line = (f"**Evidence:** {summary.get('records_for', 0)} records from {summary.get('publishers', 0)} "
                f"publishers back this; {summary.get('records_against', 0)} point the other way. "
                f"{summary.get('stated', 0)} statements are stated by sources, {summary.get('inferred', 0)} follow "
                f"from them, {summary.get('assumptions', 0)} are assumptions.")
    rows = ["| Claim | Type | How it is backed | Sources |", "|---|---|---|---|"]
    for row in as_list(table.get("rows")):
        if not isinstance(row, Mapping):
            continue
        cites = []
        for source in as_list(row.get("sources")):
            if not isinstance(source, Mapping):
                continue
            label = _markdown_safe(source.get("publisher") or "source") + (
                f", {clean_text(source.get('date'))}" if clean_text(source.get("date")) else "")
            url = clean_text(source.get("url"))
            cites.append(f"[{label}]({url})" if url.startswith(("http://", "https://")) else label)
        cell = lambda v: _markdown_safe(v).replace("|", "/")  # noqa: E731
        rows.append(f"| {cell(row.get('claim'))} | {cell(row.get('role'))} | {cell(row.get('status'))} | "
                    + ("; ".join(cites) or "-") + " |")
    against = []
    for source in as_list(table.get("against")):
        if isinstance(source, Mapping) and clean_text(source.get("quote")):
            url = clean_text(source.get("url"))
            against.append("- \u201c" + _markdown_safe(source.get("quote")) + "\u201d "
                           + (f"([{_markdown_safe(source.get('publisher'))}]({url}))"
                              if url.startswith(("http://", "https://")) else ""))
    return line, (rows if len(rows) > 2 else []), against


def render_evidence_table(item: Mapping[str, Any]) -> None:
    table = item.get("evidence_table") if isinstance(item.get("evidence_table"), Mapping) else {}
    line, rows, against = evidence_table_markdown(table)
    if line:
        st.markdown(line)
    if rows:
        # Rendered inside the "Why we think this" expander: Streamlit does not allow nested expanders.
        st.markdown("**Claims and the evidence behind each**")
        st.markdown("\n".join(rows))
        quotes = [s for r in as_list(table.get("rows")) if isinstance(r, Mapping)
                  for s in as_list(r.get("sources")) if isinstance(s, Mapping) and clean_text(s.get("quote"))]
        if quotes:
            st.markdown("**Quoted passages**")
            seen = set()
            for source in quotes:
                if source.get("evidence_id") in seen:
                    continue
                seen.add(source.get("evidence_id"))
                st.markdown("- \u201c" + _markdown_safe(source.get("quote")) + "\u201d \u2014 "
                            + _markdown_safe(source.get("publisher")))
    if against:
        st.markdown("**Evidence pointing the other way**")
        for text in against:
            st.markdown(text)


def leverage_lines(item: Mapping[str, Any]) -> list[str]:
    """v6.26: the core analysis - who holds what, who needs it, incentives, predicted move."""
    lev = item.get("leverage_analysis") if isinstance(item.get("leverage_analysis"), Mapping) else {}
    if not clean_text(lev.get("holder")):
        return []
    lines = [f"**Leverage:** {_markdown_safe(lev.get('holder'))} controls {_markdown_safe(lev.get('controls'))}, "
             f"which {_markdown_safe(lev.get('dependent'))} depends on."]
    if clean_text(lev.get("holder_incentive")):
        lines.append(f"**{_markdown_safe(lev.get('holder'))}'s incentive:** {_markdown_safe(lev.get('holder_incentive'))}")
    if clean_text(lev.get("dependent_incentive")):
        lines.append(f"**{_markdown_safe(lev.get('dependent'))}'s incentive:** "
                     f"{_markdown_safe(lev.get('dependent_incentive'))}")
    if clean_text(lev.get("predicted_move")):
        lines.append(f"**Therefore:** {_markdown_safe(lev.get('predicted_move'))}")
    return lines


def render_key_assumptions(item: Mapping[str, Any]) -> None:
    for line in leverage_lines(item):
        st.markdown(line)
    route = clean_text(item.get("insight_route"))
    if route in ROUTE_NOTES:
        st.markdown(ROUTE_NOTES[route])
    backed = item.get("source_backed") if isinstance(item.get("source_backed"), Mapping) else {}
    if backed:
        # v6.30.2: backed by its sources, shown even though sources or experts already say it.
        st.markdown(source_backed_line(backed))
    check = item.get("counterevidence_check") if isinstance(item.get("counterevidence_check"), Mapping) else {}
    if clean_text(check.get("note")):
        # v6.25: shown, not hidden, when the contrary-evidence search could not finish.
        st.markdown("**Counter-evidence check incomplete:** " + _markdown_safe(check.get("note")))
    render_evidence_table(item)
    # v13.27: Key Assumptions Check (CIA Tradecraft Primer) from the outside model's pre-mortem.
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    mortem = item.get("variant_premortem") or meta.get("variant_premortem")
    stated = [a for a in as_list((mortem or {}).get("key_assumptions") if isinstance(mortem, Mapping) else [])
              if isinstance(a, Mapping) and clean_text(a.get("assumption"))]
    if stated:
        st.markdown("**Must be true for the call:** " + "; ".join(
            _markdown_safe(a.get("assumption")) + (f" (undermined if: {_markdown_safe(a.get('undermined_by'))})"
                                                  if clean_text(a.get("undermined_by")) else "") for a in stated))
    checked = item.get("expert_commentary_checked")
    if isinstance(checked, int) and checked > 0:
        st.caption(FRONTIER_NOTE.format(n=checked))
    line, assumptions = key_assumption_lines(item)
    if line:
        st.markdown(line)
    if assumptions:
        st.markdown("**Key assumptions** (analysis, not stated by any source; "
                    "the judgment is weaker if one fails):")
        for text in assumptions:
            st.markdown("- " + text)


def _report_sources_read(report: Mapping[str, Any]) -> int:
    payload = report.get("payload") if isinstance(report.get("payload"), Mapping) else report
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), Mapping) else {}
    observed = meta.get("run_observability") if isinstance(meta.get("run_observability"), Mapping) else {}
    try:
        return int(observed.get("source_count") or meta.get("source_count") or 0)
    except (TypeError, ValueError):
        return 0


def render_proof_and_ratings(report: Mapping[str, Any], item: Mapping[str, Any], sections: Mapping[str, Any]) -> None:
    """v13.20: one line of evidence under the insight, and the reader's two yes/no answers."""
    from services import proof_line, reader_ratings
    grounding = sections.get("grounding_by_insight") if isinstance(sections.get("grounding_by_insight"), Mapping) else {}
    text = proof_line.line(item, sources_read=_report_sources_read(report), grounding_by_insight=grounding)
    if text:
        st.caption(text)
    insight_id = clean_text(item.get("insight_id") or item.get("insight_revision_id"))
    if not insight_id:
        return
    report_id = clean_text(report.get("report_id"))
    columns = st.columns(len(reader_ratings.QUESTIONS))
    for column, (question, label) in zip(columns, reader_ratings.QUESTIONS.items()):
        with column:
            current = reader_ratings.answer_for(insight_id, question)
            choice = st.radio(label, ["-", "Yes", "No"], horizontal=True,
                              index=0 if current is None else (1 if current else 2),
                              key=f"reader::{report_id}::{insight_id}::{question}")
            if choice != "-" and (current is None or (choice == "Yes") != current):
                reader_ratings.save(report_id=report_id, insight_id=insight_id, question=question,
                                    answer=choice == "Yes", insight_text=clean_text(item.get("text")),
                                    original=proof_line.is_original(item))


def _render_receipts(item: Mapping[str, Any], report: Mapping[str, Any]) -> None:
    from services import receipts
    text = clean_text(item.get("text") or item.get("insight"))
    st.caption(receipts.review_label(text))
    sections = report_sections(report)
    evidence = as_list(item.get("evidence")) + as_list(sections.get("evidence")) + as_list(sections.get("evidence_records"))
    found = receipts.rows(item, evidence)
    if not found:
        return
    with st.expander(f"Receipts: {len(found)} steps, each with its quote and source"):
        st.markdown(receipts.markdown(found))
    key = "followup::" + clean_text(item.get("insight_id") or text[:40])
    question = st.text_input("Ask a follow-up about this insight (answered only from its receipts; one Gemini call)",
                             key=key)
    if question and st.button("Answer", key=key + "::go"):
        try:
            from services.gemini_llm_service import GeminiLLMService
            llm = GeminiLLMService()
            st.markdown(receipts.follow_up(item, found, question, lambda p: llm.ask(p, temperature=0.2)))
        except Exception as error:
            st.caption(f"Follow-up failed: {type(error).__name__}")


def render_hidden_insights(
    *,
    report: Mapping[
        str,
        Any,
    ],
    items: Any,
    actor_id: str,
    session_id_value: str,
    feedback_service: UserFeedbackService,
    feedback_journal: LocalFeedbackJournal,
    telemetry: TelemetryService,
) -> None:
    """v13.20 (22 Nov 2026): original insights first; findings that their own sources or published
    analysis already state are shown apart, as background, so a reader never mistakes a restated
    headline for an insight (RUN-ACC0E1ED showed two such findings as its only insights)."""
    from services import proof_line
    originals, background = proof_line.split(as_list(items))
    if not originals:
        st.caption("No original insight this run: nothing passed the check against what the sources "
                   "and published analysis already say." + (" Background findings are below." if background else ""))
    else:
        _render_insight_cards(report=report, items=originals, actor_id=actor_id,
                              session_id_value=session_id_value, feedback_service=feedback_service,
                              feedback_journal=feedback_journal, telemetry=telemetry)
    if background:
        st.markdown("#### Already in the coverage (background, not counted as insights)")
        st.caption("Backed by their sources, but the sources or published analysis already say this.")
        _render_insight_cards(report=report, items=background, actor_id=actor_id,
                              session_id_value=session_id_value, feedback_service=feedback_service,
                              feedback_journal=feedback_journal, telemetry=telemetry)


def _render_insight_cards(
    *,
    report: Mapping[
        str,
        Any,
    ],
    items: Any,
    actor_id: str,
    session_id_value: str,
    feedback_service: UserFeedbackService,
    feedback_journal: LocalFeedbackJournal,
    telemetry: TelemetryService,
) -> None:
    values = as_list(
        items
    )

    if not values:
        return

    for index, item in enumerate(
        values,
        start=1,
    ):
        with st.container(
            border=True
        ):
            render_structured_item(
                item,
                numbered=True,
                index=index,
            )

            if isinstance(item, Mapping):
                # v13.32 (research report of 23 Nov, item 5): the full write-up, every sentence verified
                # against its sources; shown only when it exists - the checked short insight stays above.
                _meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
                full = str(item.get("analysis") or _meta.get("expanded_analysis") or "").strip()
                if full:
                    with st.expander("Full analysis (every sentence checked against its sources)"):
                        st.markdown(full)
                # v13.33: the variant view card - question, what is already said, our view and its basis,
                # probability averaged over several forecasts, signposts, what would prove it wrong.
                card_text = str(item.get("forecast_card_text") or "").strip()
                if not card_text and isinstance(_meta.get("forecast_card"), Mapping):
                    try:
                        from services import forecast_card as _fc
                        card_text = _fc.text(_meta["forecast_card"])
                    except Exception:
                        card_text = ""
                if card_text:
                    with st.expander("Forecast card (probability averaged over several forecasts)"):
                        st.text(card_text)
                # v13.37 (services/receipts.py; research report of 6 Dec, section 5): who reviewed it, the
                # receipts behind every step, and a follow-up question answered only from them.
                try:
                    _render_receipts(item, report)
                except Exception as error:   # never break the report view
                    st.caption(f"Receipts unavailable: {type(error).__name__}")
                try:
                    render_proof_and_ratings(report, item, report_sections(report))
                except Exception as error:   # never break the report view
                    st.caption(f"Proof line unavailable: {type(error).__name__}")

            if isinstance(
                item,
                Mapping,
            ):
                novel = clean_text(
                    item.get("novel_proposition")
                )
                anomaly = clean_text(
                    item.get("triggering_anomaly")
                )
                quality_check = (
                    item.get("insight_quality_check")
                    if isinstance(
                        item.get("insight_quality_check"),
                        Mapping,
                    )
                    else {}
                )
                derivation = (
                    item.get("derivation_summary")
                    if isinstance(
                        item.get("derivation_summary"),
                        Mapping,
                    )
                    else {}
                )
                likelihood = (
                    item.get("likelihood_assessment")
                    if isinstance(
                        item.get("likelihood_assessment"),
                        Mapping,
                    )
                    else {}
                )

                if novel:
                    st.markdown(
                        "**Novel proposition:** "
                        + novel
                    )

                why_not_obvious = clean_text(
                    quality_check.get(
                        "why_not_obvious"
                    )
                )
                if why_not_obvious:
                    st.markdown(
                        "**Why this is easy to miss:** "
                        + why_not_obvious
                    )

                if anomaly:
                    st.markdown(
                        "**Triggering anomaly / question:** "
                        + anomaly
                    )

                if derivation:
                    with st.expander(
                        "Why we think this",
                        expanded=True,
                    ):
                        observations = as_list(
                            derivation.get(
                                "observations"
                            )
                        )
                        if observations:
                            st.markdown(
                                "**Observed evidence**"
                            )
                            for observation in observations:
                                if isinstance(
                                    observation,
                                    Mapping,
                                ):
                                    observation_text = clean_text(
                                        observation.get(
                                            "text"
                                        )
                                    )
                                else:
                                    observation_text = clean_text(
                                        observation
                                    )
                                if observation_text:
                                    st.markdown(
                                        "- "
                                        + observation_text
                                    )

                        mechanism = clean_text(
                            derivation.get(
                                "mechanism"
                            )
                        )
                        if mechanism:
                            st.markdown(
                                "**Mechanism:** "
                                + mechanism
                            )

                        render_key_assumptions(item)

                        discrimination = clean_text(
                            derivation.get(
                                "discrimination"
                            )
                        )
                        if discrimination:
                            st.markdown(
                                "**Why this explanation fits better:** "
                                + discrimination
                            )

                        analogues = as_list(
                            derivation.get(
                                "historical_or_analogical_support"
                            )
                        )
                        if analogues:
                            st.markdown(
                                "**Historical / analogous support**"
                            )
                            for analogue in analogues:
                                if not isinstance(
                                    analogue,
                                    Mapping,
                                ):
                                    continue
                                case = clean_text(
                                    analogue.get(
                                        "case"
                                    )
                                )
                                match = clean_text(
                                    analogue.get(
                                        "mechanism_match"
                                    )
                                )
                                difference = clean_text(
                                    analogue.get(
                                        "important_difference"
                                    )
                                )
                                text_parts = [
                                    value
                                    for value in (
                                        case,
                                        match,
                                        (
                                            "Difference: "
                                            + difference
                                            if difference
                                            else ""
                                        ),
                                    )
                                    if value
                                ]
                                if text_parts:
                                    st.markdown(
                                        "- "
                                        + " — ".join(
                                            text_parts
                                        )
                                    )

                        counter_cases = as_list(
                            derivation.get(
                                "counter_cases"
                            )
                        )
                        if counter_cases:
                            st.markdown(
                                "**Counter-case / alternative precedent**"
                            )
                            for counter_case in counter_cases:
                                if isinstance(
                                    counter_case,
                                    Mapping,
                                ):
                                    case = clean_text(
                                        counter_case.get(
                                            "case"
                                        )
                                    )
                                    why = clean_text(
                                        counter_case.get(
                                            "why_it_matters"
                                        )
                                    )
                                    counter_text = " — ".join(
                                        value
                                        for value in (
                                            case,
                                            why,
                                        )
                                        if value
                                    )
                                else:
                                    counter_text = clean_text(
                                        counter_case
                                    )
                                if counter_text:
                                    st.markdown(
                                        "- "
                                        + counter_text
                                    )

                        consequence_chain = as_list(
                            derivation.get(
                                "consequence_chain"
                            )
                        )
                        if consequence_chain:
                            st.markdown(
                                "**If this is true, what follows**"
                            )
                            for consequence in consequence_chain:
                                if isinstance(
                                    consequence,
                                    Mapping,
                                ):
                                    consequence_text = clean_text(
                                        consequence.get(
                                            "text"
                                        )
                                    )
                                    epistemic = clean_text(
                                        consequence.get(
                                            "epistemic_level"
                                        )
                                    )
                                    if (
                                        consequence_text
                                        and epistemic
                                    ):
                                        consequence_text += (
                                            " _["
                                            + epistemic
                                            + "]_"
                                        )
                                else:
                                    consequence_text = clean_text(
                                        consequence
                                    )
                                if consequence_text:
                                    st.markdown(
                                        "- "
                                        + consequence_text
                                    )

                        falsifiers = [
                            clean_text(value)
                            for value in as_list(
                                derivation.get(
                                    "falsifiers"
                                )
                            )
                            if clean_text(value)
                        ]
                        if falsifiers:
                            st.markdown(
                                "**What would weaken / falsify it**"
                            )
                            for value in falsifiers:
                                st.markdown(
                                    "- "
                                    + value
                                )

                        watch_signals = [
                            clean_text(value)
                            for value in as_list(
                                derivation.get(
                                    "watch_signals"
                                )
                            )
                            if clean_text(value)
                        ]
                        if watch_signals:
                            st.markdown(
                                "**What to watch next**"
                            )
                            for value in watch_signals:
                                st.markdown(
                                    "- "
                                    + value
                                )

                likelihood_label = clean_text(
                    likelihood.get(
                        "label"
                    )
                )
                likelihood_basis = clean_text(
                    likelihood.get(
                        "basis"
                    )
                )
                if (
                    likelihood_label
                    and likelihood_label
                    != "not_applicable"
                ):
                    from services.estimative_language import icd203
                    estimate = icd203(likelihood_label)
                    st.markdown(
                        "**Likelihood (ICD 203 scale):** "
                        + (estimate["text"] if estimate else likelihood_label.replace("_", " ").title())
                    )
                    if likelihood_basis:
                        st.caption(
                            likelihood_basis
                        )

                st.divider()

                render_insight_feedback_controls(
                    report=report,
                    insight_item=item,
                    actor_id=actor_id,
                    session_id_value=(
                        session_id_value
                    ),
                    feedback_service=(
                        feedback_service
                    ),
                    feedback_journal=(
                        feedback_journal
                    ),
                    telemetry=telemetry,
                )


def split_material_landscape(
    sections: Mapping[str, Any],
) -> tuple[list[Any], list[Any]]:
    """Events the findings actually cite, and the rest of the considered corpus.

    Every considered event stays visible for audit, but only events whose
    evidence is cited by a released finding (hidden insight, connection,
    underlying dynamic, second-order effect, counterevidence) lead the
    Event Landscape. With no released finding, all events are shown as before.
    """
    landscape = as_list(sections.get("event_landscape"))
    cited: set[str] = set()
    for key in (
        "hidden_insights",
        "connections",
        "what_is_happening_underneath",
        "second_order_effects",
        "counterevidence_and_alternative_explanations",
    ):
        for item in as_list(sections.get(key)):
            cited.update(evidence_ids(item))
    if not cited:
        return landscape, []
    material, other = [], []
    for item in landscape:
        (material if cited.intersection(evidence_ids(item)) else other).append(item)
    if not material:
        return landscape, []
    return material, other


def insight_ranking_lines(evaluation: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """v6.31: (top strategic insights, the rest) - judged and ranked; nothing is removed."""
    names = {"decision_relevance": "decision relevance", "mechanism": "mechanism",
             "leverage_incentives": "leverage and incentives", "predictive_specificity": "specificity",
             "informational_lift": "adds to the sources", "actor_specificity": "specific to these actors"}
    top, rest = [], []
    for item in as_list(evaluation.get("items")):
        if not isinstance(item, Mapping):
            continue
        head = (f"**#{item.get('rank')} of {item.get('of')}: {_markdown_safe(item.get('band')).capitalize()}**"
                f" · Strategic value {item.get('score')}/12 · {_markdown_safe(item.get('provenance_label'))}")
        corroboration = ", ".join(_markdown_safe(c) for c in as_list(item.get("corroboration")) if clean_text(c))
        if corroboration:
            head += f" (corroborated by {corroboration})"
        if clean_text(item.get("pairwise_stability")):
            head += f" · Pairwise stability {item.get('pairwise_stability')}"
        dims = item.get("dimensions") if isinstance(item.get("dimensions"), Mapping) else {}
        weak = [names[d] for d in names if dims.get(d) == 0]
        line = head + "  \n" + _markdown_safe(item.get("text"))
        audit = item.get("substance") if isinstance(item.get("substance"), Mapping) else {}
        if clean_text(audit.get("plain_claim")):
            line += "  \n  **Plain claim:** " + _markdown_safe(audit.get("plain_claim"))
            if audit.get("lift_eligible"):
                line += "  \n  **What changes:** " + _markdown_safe(audit.get("decision_change"))
            else:
                line += "  \n  _No additional supported strategic insight established by the substance audit._"
            if clean_text(audit.get("key_assumption")):
                line += "  \n  **Assumption:** " + _markdown_safe(audit.get("key_assumption"))
        if weak:
            line += f"  \n  _Missing: {', '.join(weak)}_"
        (top if len(top) < 3 else rest).append(line)
    return top, rest


def render_insight_ranking(sections: Mapping[str, Any]) -> None:
    evaluation = sections.get("insight_evaluation") if isinstance(sections, Mapping) else None
    if not isinstance(evaluation, Mapping) or clean_text(evaluation.get("status")) != "complete":
        return
    top, rest = insight_ranking_lines(evaluation)
    if not top:
        return
    has_lift = any(isinstance(i, Mapping) and (i.get("substance") or {}).get("lift_eligible")
                   for i in as_list(evaluation.get("items")))
    has_audit = any(isinstance(i, Mapping) and "substance" in i for i in as_list(evaluation.get("items")))
    st.subheader("Ranked observations — no additional insight established" if has_audit and not has_lift
                 else "Top strategic insights")
    st.caption("Source support and strategic usefulness are separate judgments. Items with no established "
               "additional inference remain labelled as observations or weak analysis. Each is scored on 12 yes/no checks (decision "
               "relevance, mechanism, leverage and incentives, specificity, what it adds, specific to these actors) "
               "and ranked by side-by-side comparisons judged in both orders. Expert-backed items are kept and "
               "labelled. Details of each item are in its section below.")
    for line in top:
        st.markdown(line)
    if rest:
        with st.expander(f"The other {len(rest)} ranked items"):
            for line in rest:
                st.markdown(line)


BLOCKER_NOTES = {  # v6.34: plain words for the lab's promotion blockers
    "direct_evidence_required_for_intent_attribution": "it claims intent (e.g. 'calculated', 'designed to') that no source states",
    "absolute_or_exclusive_claim_requires_direct_support": "it uses an absolute claim (e.g. 'impossible', 'uniquely') that no source states",
    "legal_semantic_mechanism_requires_direct_statutory_support": "it rests on a legal or naming argument that no statute quoted supports",
}
GROUNDING_NOTES = {"supported": "stated by the sources", "inference_supported": "follows from the sources",
                   "partially_supported": "only partly backed", "unsupported": "not backed by the cited sources",
                   "insufficient_evidence": "not enough evidence", "contradicted": "contradicted by a source"}


def _leverage_line(lev: Mapping[str, Any]) -> str:
    holder, counterparty = clean_text(lev.get("holder")), clean_text(lev.get("counterparty"))
    if not (holder and counterparty):
        return ""
    line = f"**Leverage:** {_markdown_safe(holder)} → {_markdown_safe(counterparty)}"
    if clean_text(lev.get("control_point")):
        line += f"; controls: {_markdown_safe(lev.get('control_point'))}"
    if clean_text(lev.get("dependency")):
        line += f"; {_markdown_safe(counterparty)} needs: {_markdown_safe(lev.get('dependency'))}"
    return line


LEVERAGE_TEST_NOTES = {   # v6.36.4: resource-dependence test (dependence + few alternatives + asymmetry)
    "passed": "dependence, limited alternatives and one-sided dependence are all backed by the sources",
    "not_established": "not every part of the test is backed by the sources, so this is not established leverage",
    "incomplete": "the counterparty's alternatives or the holder's own dependence were not stated, so leverage is "
                  "not established",
}


def render_fact_brief(sections: Mapping[str, Any]) -> None:
    """v12: the gaps the sources show (dates, amounts), computed by code - shown when no insight
    was released, so the run still gives its strongest checkable finding."""
    gaps = [g for g in as_list(sections.get("computed_gaps")) if isinstance(g, Mapping)]
    if not gaps:
        return
    st.markdown("**Fact brief: gaps the sources show** (calculated from the dates and amounts in the "
                "sources; what caused them is not analysed here)")
    for gap in gaps[:4]:
        ids = ", ".join(clean_text(i) for i in as_list(gap.get("evidence_ids")) if clean_text(i))
        st.markdown(f"- {_markdown_safe(clean_text(gap.get('development')))[:90]}: "
                    f"{_markdown_safe(clean_text(gap.get('text')))}" + (f" *({ids})*" if ids else ""))


def hypothesis_lines(item: Mapping[str, Any], verified: bool) -> list[str]:
    """v6.34: one strategic hypothesis, verified or not yet backed, with its evidence and gaps."""
    thesis = clean_text(item.get("thesis") or item.get("insight") or item.get("text"))
    if not thesis:
        return []
    label = ("**Verified** · " if verified else "**Analysis** · " if item.get("status") == "analysis"
             else "**Not yet backed** · ")
    lines = [label + _markdown_safe(thesis)]
    # v10.3: how strong the inference is (graded in the lab's evolution step), and whether
    # another explanation fits the facts as well.
    strength = clean_text(item.get("strength_label"))
    if strength:
        lines.append(f"- *Inference: {_markdown_safe(strength)}*")
    checks = item.get("field_checks") if isinstance(item.get("field_checks"), Mapping) else {}

    def tag(field: str) -> str:
        """v6.34.1: each displayed field shows its own source-check result."""
        status = clean_text(checks.get(field))
        if status in {"supported", "inference_supported"}:
            return f" *({GROUNDING_NOTES[status]})*"
        if status and status != "not_checked":
            return f" *({GROUNDING_NOTES.get(status, status)} - analysis only)*"
        return " *(not checked against the sources)*"

    lev = item.get("leverage") if isinstance(item.get("leverage"), Mapping) else {}
    if _leverage_line(lev):
        lines.append("- " + _leverage_line(lev) + tag("leverage"))
        # v6.36.4: the other two parts of the leverage test, each with its own check.
        if clean_text(lev.get("outside_option")):
            lines.append(f"- **{_markdown_safe(lev.get('counterparty'))}'s alternatives:** "
                         + _markdown_safe(lev.get("outside_option")) + tag("leverage_alternatives"))
        if clean_text(lev.get("holder_dependence")):
            lines.append(f"- **What {_markdown_safe(lev.get('holder'))} needs back:** "
                         + _markdown_safe(lev.get("holder_dependence")) + tag("leverage_asymmetry"))
        test = clean_text(item.get("leverage_test"))
        if test in LEVERAGE_TEST_NOTES:
            lines.append(f"- **Leverage test:** {'passed' if test == 'passed' else 'not passed'} - "
                         + LEVERAGE_TEST_NOTES[test])
    for key, label, basis in (("likely_actor_move", "Likely move", "actor_move_basis"),
                              ("likely_countermove", "Countermove", "countermove_basis")):
        if clean_text(item.get(key)):
            lines.append(f"- **{label}:** {_markdown_safe(item.get(key))}" + tag(key))
            # v6.36.5: what the actor has already done that the prediction rests on, or "a guess".
            if clean_text(item.get(basis)):
                lines.append(f"  - *Based on what it has already done:* {_markdown_safe(item.get(basis))}" + tag(basis))
            else:
                lines.append("  - *A guess: no past behaviour in the sources is cited for this move.*")
    if as_list(item.get("from_user")):   # v6.36.5
        lines.append("- *Developed from your own hypothesis "
                     + ", ".join(_markdown_safe(x) for x in as_list(item.get("from_user"))) + ".*")
    for key, label in (("why_not_obvious", "Why it isn't obvious"), ("watch_signal", "Watch for"),
                       ("falsifier", "Would be wrong if")):
        if clean_text(item.get(key)):
            lines.append(f"- **{label}:** {_markdown_safe(item.get(key))}")
    narrowed = item.get("narrowed_from") if isinstance(item.get("narrowed_from"), Mapping) else {}
    if narrowed:
        # Nov 2026: the bolder first version is not "overstated" by fiat - parts of it are not backed
        # by the sources. It is listed under "Hypotheses to investigate" with those open points.
        lines.append("- *Narrowed to what the sources back. The bolder first version (shown under Hypotheses to "
                     "investigate, with the parts the sources do not back):* "
                     + _markdown_safe(narrowed.get("thesis"))[:300])
    quotes = []
    for q in as_list(item.get("supporting_evidence")):
        if isinstance(q, Mapping):   # v6.34.1: quote with its source link, publisher and rating
            text, url = clean_text(q.get("text")), clean_text(q.get("url"))
            if not text:
                continue
            who = ", ".join(x for x in (_markdown_safe(q.get("publisher")), _markdown_safe(q.get("credibility"))) if x)
            src = (f" ([{who or 'source'}]({url}))" if url.startswith(("http://", "https://"))
                   else f" ({who})" if who else " (source not linked)")
            quotes.append("\u201c" + _markdown_safe(text)[:200] + "\u201d" + src)
        elif clean_text(q):
            quotes.append("\u201c" + _markdown_safe(q)[:200] + "\u201d (source not linked)")
    if quotes:
        lines.append("- **Backed by:** " + " · ".join(quotes[:3]))
    lines += earlier_coverage_lines(item)
    if not verified:
        reasons = []
        grounding = item.get("grounding") if isinstance(item.get("grounding"), Mapping) else {}
        for part in ("thesis", "mechanism"):
            status = clean_text(grounding.get(part))
            if status and status not in {"supported", "inference_supported"}:
                reasons.append(f"the {part} is {GROUNDING_NOTES.get(status, status)}")
        reasons += [BLOCKER_NOTES.get(b, b) for b in as_list(item.get("promotion_blockers"))]
        reasons += [clean_text(r).replace("_", " ") for r in as_list(item.get("failure_reasons"))]
        if reasons:
            lines.append("- **Why not yet backed:** " + "; ".join(_markdown_safe(r) for r in reasons[:4]))
        needed = [clean_text(x.get("claim")) for x in as_list(item.get("research_needed")) if isinstance(x, Mapping)]
        ask = clean_text(item.get("research_question")) or (needed[0] if needed else "")
        if ask:
            lines.append("- **What would confirm it:** " + _markdown_safe(ask)[:300])
        attempt = item.get("narrowed_attempt") if isinstance(item.get("narrowed_attempt"), Mapping) else {}
        if attempt:
            lines.append("- *A narrower version was also checked and is still not backed:* "
                         + _markdown_safe(attempt.get("thesis"))[:300])
    return lines


def render_strategic_hypotheses(sections: Mapping[str, Any], exclude_ids: Iterable[str] = ()) -> None:
    """v6.34: the hypothesis lab's output was saved but never shown.
    exclude_ids: hypotheses already shown under "Hypotheses to investigate" (plan fix E)."""
    lab = sections.get("strategic_hypotheses") if isinstance(sections, Mapping) else None
    lab = lab if isinstance(lab, Mapping) else {}
    evaluation = sections.get("insight_evaluation") if isinstance(sections.get("insight_evaluation"), Mapping) else {}
    verified = [h for h in as_list(lab.get("verified")) if isinstance(h, Mapping)]
    # The lab's own hypotheses first (they carry the leverage chain), then claim-gate near misses.
    unverified, seen, excluded = [], set(), {clean_text(x) for x in exclude_ids}
    for h in as_list(lab.get("promising_unverified")) + as_list(evaluation.get("promising_unverified")):
        if isinstance(h, Mapping) and clean_text(h.get("id")) and clean_text(h.get("id")) in excluded:
            continue
        key = clean_text(isinstance(h, Mapping) and (h.get("thesis") or h.get("insight") or h.get("text"))).casefold()
        if isinstance(h, Mapping) and key and key not in seen:
            seen.add(key)
            unverified.append(h)
    unverified = unverified[:10]
    if not verified and not unverified:
        return
    st.subheader("Strategic hypotheses")
    st.caption(f"{lab.get('raw_count', 0)} candidate ideas were generated, attacked and evolved into "
               f"{lab.get('evolved_count', 0)}. Verified means source-checked, not proven novel or useful; strategic value is assessed separately. "
               "Ones not yet backed are shown so a strong idea is not lost: read them as hypotheses to research, "
               "not findings.")
    mine = [h for h in as_list(lab.get("user_hypotheses")) if isinstance(h, Mapping)]
    if mine:   # v6.36.5: your own hypotheses, tested under the same rules
        used = {u for item in list(verified) + list(unverified) for u in as_list(item.get("from_user"))}
        st.caption("Your hypotheses tested this run: " + "; ".join(
            f"{_markdown_safe(h.get('id'))} " + ("(developed below)" if h.get("id") in used
                                                 else "(the facts did not support it, so it was dropped)")
            for h in mine))
    for item in verified:
        st.markdown("\n".join(hypothesis_lines(item, True)))
    if unverified:
        with st.expander(f"{len(unverified)} hypotheses not yet backed by the sources", expanded=not verified):
            for item in unverified:
                st.markdown("\n".join(hypothesis_lines(item, False)))


def _profile_meta(sections: Mapping[str, Any]) -> Mapping[str, Any]:
    meta = sections.get("analysis_metadata") if isinstance(sections.get("analysis_metadata"), Mapping) else {}
    profile = meta.get("organisation_profile") if isinstance(meta.get("organisation_profile"), Mapping) else {}
    return profile


def render_profile_note(sections: Mapping[str, Any]) -> None:
    """v6.35: which arm of the experiment this report is (baseline or organisation profile)."""
    profile = _profile_meta(sections)
    if profile.get("used"):
        st.caption(f"Organisation profile used: {_markdown_safe(profile.get('name'))} - decision goal: "
                   f"{_markdown_safe(profile.get('decision_goal'))} (profile {clean_text(profile.get('fingerprint'))})")
    elif profile:
        st.caption("No organisation profile (baseline run).")


def rating_items(sections: Mapping[str, Any]) -> list[dict[str, str]]:
    """Every item worth rating (v6.36.6: shared with compare_runs.py's blind export)."""
    from services import insight_ratings
    return insight_ratings.rating_items(sections)


def render_rating_form(report: Mapping[str, Any], sections: Mapping[str, Any]) -> None:
    """v6.35: your ratings are the measure for experiments (data/insight_ratings.jsonl)."""
    from services import insight_ratings
    items = rating_items(sections)
    if not items:
        return
    report_id = clean_text(report.get("report_id"))
    payload = report.get("payload") if isinstance(report.get("payload"), Mapping) else {}
    run_id = clean_text(report.get("run_id") or payload.get("run_id") or sections.get("run_id"))
    earlier = {r["item_key"]: r for r in insight_ratings.load() if r.get("report_id") == report_id}
    done = {key: r["rating"] for key, r in earlier.items()}
    with st.expander(f"Rate these items ({len(done)} of {len(items)} rated)", expanded=False):
        st.caption("For an experiment, rate BLIND instead: python compare_runs.py --blind-export, then "
                   "--blind-import (v6.36.6) - here you can see which run you are rating, which can sway ratings.")
        st.caption("Your ratings decide whether a change is kept (for example the organisation profile). "
                   "Useful = you would act on it or it changed your view; meh = true but you knew it or it is generic; "
                   "poor = wrong, vague or not strategic.")
        with st.form(key=f"ratings::{report_id}"):
            answers = []
            options = ["not rated", "useful", "meh", "poor"]
            for n, item in enumerate(items):
                st.markdown(f"**{_markdown_safe(item['label'])}** - {_markdown_safe(item['text'])[:400]}")
                current = done.get(item["key"], "not rated")
                choice = st.radio("Rating", options, index=options.index(current), horizontal=True,
                                  key=f"rate::{report_id}::{n}")
                reason = st.text_input("Why (one line, optional)", key=f"why::{report_id}::{n}",
                                       value=clean_text((earlier.get(item["key"]) or {}).get("reason")))
                answers.append((item, choice, reason))
            if st.form_submit_button("Save my ratings"):
                saved = insight_ratings.save(
                    {"report_id": report_id, "run_id": run_id, "item_key": item["key"], "kind": item["kind"],
                     "text": item["text"], "rating": choice, "reason": reason,
                     "profile_used": bool(_profile_meta(sections).get("used"))}
                    for item, choice, reason in answers if choice in insight_ratings.RATINGS)
                st.success(f"Saved {saved} ratings.")


def earlier_coverage_lines(item: Mapping[str, Any]) -> list[str]:
    """Memory pass: earlier-run facts a hypothesis relies on, always shown with their dates."""
    used = [e for e in as_list(item.get("earlier_facts_used")) if isinstance(e, Mapping)]
    if not used:
        return []
    lines = ["- **Uses coverage from earlier runs** (a pattern over time, not confirmation of this run's news):"]
    for e in used[:4]:
        when = "; ".join(x for x in (f"occurred {clean_text(e.get('occurred'))}" if clean_text(e.get("occurred")) else "",
                                     f"reported {clean_text(e.get('reported'))}" if clean_text(e.get("reported")) else "")
                         if x) or "date not recorded"
        lines.append(f"  - {_markdown_safe(e.get('fact_id'))} ({when}): {_markdown_safe(e.get('text'))[:220]}")
    return lines


def investigation_lines(item: Mapping[str, Any]) -> list[str]:
    """Plan fix E: one hypothesis to investigate - what the sources establish, kept apart from
    what is unresolved or assumed, the reasoning step, and what would disprove it."""
    from services import hypothesis_tier as tier
    thesis = clean_text(item.get("thesis"))
    if not thesis:
        return []
    lines = ["**" + _markdown_safe(thesis) + "**"]
    if item.get("status") == "analysis":
        stated = "; ".join(_markdown_safe(a) for a in as_list(item.get("key_assumptions")) if clean_text(a))
        lines.append("*Analysis: the facts are sourced and every reasoning step follows from them except one, "
                     "stated here as the assumption:* " + stated)
    if clean_text(item.get("_rating")):
        lines.append(f"*You rated this {clean_text(item.get('_rating'))}.*")
    lines.append(f"- **What the sources establish** ({tier.coverage(item)}):")
    for quote in tier.premises(item)[:4]:
        url, who = clean_text(quote.get("url")), _markdown_safe(quote.get("publisher")) or "source"
        src = f"[{who}]({url})" if url.startswith(("http://", "https://")) else who
        lines.append("  - “" + _markdown_safe(quote.get("text"))[:220] + "” (" + src + ")")
    grounding = item.get("grounding") if isinstance(item.get("grounding"), Mapping) else {}
    if clean_text(item.get("mechanism")):
        status = clean_text(grounding.get("mechanism"))
        lines.append("- **Reasoning step:** " + _markdown_safe(item.get("mechanism"))
                     + (f" *({GROUNDING_NOTES.get(status, status)})*" if status else ""))
    assumed = tier.assumptions(item)
    if assumed:
        lines.append("- **Assumed, not stated by any source:** " + "; ".join(_markdown_safe(a) for a in assumed[:3]))
    unresolved = tier.open_points(item)
    if unresolved:
        lines.append("- **Not established by the sources:**")
        lines += ["  - " + _markdown_safe(point) for point in unresolved[:4]]
    lines += earlier_coverage_lines(item)
    for key, label in (("falsifier", "Would be wrong if"), ("watch_signal", "Watch for")):
        if clean_text(item.get(key)):
            lines.append(f"- **{label}:** {_markdown_safe(item.get(key))}")
    return lines



def investigation_extra_lines(item: Mapping[str, Any]) -> list[str]:
    """Every unresolved point omitted from the short preview remains accessible."""
    from services import hypothesis_tier as tier
    lines = []
    for point in tier.assumptions(item)[3:]:
        lines.append("- **Assumed, not stated by any source:** " + _markdown_safe(point))
    for point in tier.open_points(item)[4:]:
        lines.append("- **Not established by the sources:** " + _markdown_safe(point))
    return lines


def render_hypotheses_to_investigate(items: Iterable[Mapping[str, Any]]) -> None:
    """Plan fix E: near misses shown expanded, labelled as hypotheses, never as insights."""
    items = [item for item in items if isinstance(item, Mapping)]
    if not items:
        return
    st.subheader("Hypotheses to investigate")
    st.caption("Not insights. Each rests on facts the sources state plus reasoning they do not state; "
               "nothing here is contradicted by a source. Check the open points before acting on one.")
    for item in items:
        st.markdown("\n".join(investigation_lines(item)))
        extra = investigation_extra_lines(item)
        if extra:
            with st.expander(f"{len(extra)} more assumptions and unresolved points"):
                st.markdown("\n".join(extra))


def render_lead_inference(report: Mapping[str, Any], sections: Mapping[str, Any]) -> None:
    """The report always opens with its strongest inference, under its own label (never relabelled)."""
    from services import inference_summary
    ratings: dict[str, str] = {}
    try:
        from services import insight_ratings
        report_id = clean_text(report.get("report_id"))
        ratings = {r["item_key"]: r["rating"] for r in insight_ratings.load() if r.get("report_id") == report_id}
    except Exception:
        ratings = {}
    lead = inference_summary.lead(sections, ratings)
    st.subheader("Main inference this run")
    if not lead:
        st.warning("This report contains no inference beyond the news itself.")
        return
    st.caption(lead["label"])
    st.markdown("**" + _markdown_safe(lead["text"]) + "**")
    if lead["kind"] == "hypothesis":
        st.caption("Details are under \"Hypotheses to investigate\" below.")


def _investigation_items(report: Mapping[str, Any], sections: Mapping[str, Any]) -> list[dict[str, Any]]:
    from services import hypothesis_tier as tier
    ratings: dict[str, str] = {}
    try:   # your own ratings of these same saved items order them first
        from services import insight_ratings
        report_id = clean_text(report.get("report_id"))
        ratings = {r["item_key"]: r["rating"] for r in insight_ratings.load() if r.get("report_id") == report_id}
    except Exception:
        ratings = {}
    return tier.select(sections, ratings)


def render_main_finding(
    report: Mapping[str, Any],
    sections: Mapping[str, Any],
    report_outcome: str,
) -> None:
    """The four-section report contract (docs/PRODUCT_SPEC.md), shown before the tabs.

    Section 2 (briefing + implications + any cited analogy) always renders;
    section 4 is the hidden insight or "None this run". A legacy verified
    connection is listed with the other checked connections, never as a
    separate "main finding".
    """
    render_profile_note(sections)
    render_lead_inference(report, sections)
    render_insight_ranking(sections)
    investigate = _investigation_items(report, sections)
    render_strategic_hypotheses(sections, exclude_ids=[clean_text(i.get("id")) for i in investigate])
    render_rating_form(report, sections)
    render_editorial_briefing(sections)
    hidden = [item for item in as_list(sections.get("hidden_insights")) if isinstance(item, Mapping)]
    findings = [item for item in as_list(sections.get("strategic_findings")) if isinstance(item, Mapping)]
    connections = [item for item in as_list(sections.get("connections")) if isinstance(item, Mapping)]
    developments = [item for item in as_list(sections.get("developments_to_watch")) if isinstance(item, Mapping)]
    st.subheader("Hidden cross-actor insight")
    if hidden:
        st.markdown("**" + clean_text(hidden[0].get("text")) + "**")
        confidence_line, assumptions = key_assumption_lines(hidden[0])
        if confidence_line:
            st.markdown(confidence_line)
        if assumptions:
            st.caption("Every fact and the conclusion were checked against their cited sources; "
                       f"{len(assumptions)} reasoning step(s) are labelled as assumptions. "
                       "Details are in the Hidden Insights tab.")
        else:
            st.caption("Every premise, mechanism step and conclusion sentence was checked against its cited sources. "
                       "Details are in the Hidden Insights tab.")
    else:
        st.markdown("**None this run.**")
        st.caption("No candidate passed every evidence check for a hidden insight. The briefing above is complete.")
        render_fact_brief(sections)
    render_hypotheses_to_investigate(investigate)
    checked_connections = [clean_text(item.get("text") or item.get("connection")) for item in connections]
    checked_connections += [
        clean_text(item.get("text")) for item in findings
        if enum_text(item.get("finding_tier")) == "strategic_connection" and not hidden
    ]
    checked_connections = [text for text in dict.fromkeys(checked_connections) if text]
    if checked_connections:
        st.markdown("**Connections between developments that the sources back:**")
        for text in checked_connections[:5]:
            st.markdown("- " + _markdown_safe(text))
    if developments and not hidden:
        st.markdown("**Developments behind the briefing (sources' own words):**")
        for item in developments[:5]:
            render_development(item, expanded=False)


def _briefing_meta(citations: Any, sources: Mapping[str, Mapping[str, Any]]) -> str:
    labels = []
    for citation in as_list(citations):
        if not isinstance(citation, Mapping):
            continue
        ref = sources.get(clean_text(citation.get("source_id")), {})
        label = _markdown_safe(ref.get("publisher") or ref.get("title")) or clean_text(citation.get("fact_id"))
        url = clean_text(ref.get("url"))
        text = f"[{label}]({url})" if url.startswith(("http://", "https://")) else label
        date = clean_text(citation.get("date"))[:10]
        labels.append(f"{text} {date}".strip())
    unique = list(dict.fromkeys(label for label in labels if label))
    return " · ".join(unique[:4])



def _publishers(source_ids: Any, sources: Mapping[str, Mapping[str, Any]]) -> int:
    from services import source_credibility as credibility
    names = []
    for source_id in as_list(source_ids):
        ref = sources.get(clean_text(source_id), {})
        names.append((clean_text(ref.get("publisher")) or credibility.host_of(clean_text(ref.get("url")))
                      or clean_text(source_id)).casefold())
    return len(dict.fromkeys(n for n in names if n))


def corroboration_note(per_fact: Any, sources: Mapping[str, Mapping[str, Any]]) -> str:
    """v6.36.7 (GPT review of v6.36.6; Admiralty / NATO system): corroboration is PER stated fact - how
    many different publishers back that same fact. Different publishers backing different facts is
    not corroboration. Distinct publishers, not checked for copying each other."""
    rows = [r for r in as_list(per_fact) if isinstance(r, Mapping)]
    if not rows:
        return ""
    confirmed = sum(1 for r in rows if _publishers(r.get("source_ids"), sources) >= 2)
    if confirmed == len(rows):
        return (f"each of its {len(rows)} stated facts is backed by 2 or more different publishers" if len(rows) > 1
                else "its stated fact is backed by 2 or more different publishers")
    if confirmed == 0:
        return ("its stated facts each rest on one publisher (not independently confirmed)" if len(rows) > 1
                else "its stated fact rests on one publisher (not independently confirmed)")
    return (f"{confirmed} of its {len(rows)} stated facts are backed by 2 or more different publishers; "
            "the others rest on one")


# v6.36.3: the implication fields the briefing renders with an assumption label, per basis.
IMPLICATION_FIELDS_SHOWN = {
    "leverage": {"mechanism", "counterparty_alternatives", "holder_dependence"},
    "precedent": {"base_rate"},
    "incentive": {"economic_or_strategic_effect", "attractive_move", "counterparty_consequence", "position_shift"},
}

def bottom_line_lines(sections: Mapping[str, Any]) -> list[str]:
    """12 Nov 2026: conclusion first (BLUF - bottom line up front; ICD 203 "implications for the
    customer"). The single strongest judgment, how likely it is, what to do next and what to watch,
    before any background. Order of preference: a released leverage insight, else a leverage /
    precedent / policy implication from the briefing, else a verified lab hypothesis. Empty when
    the run produced none of them (nothing is invented to fill the slot)."""
    from services.estimative_language import icd203
    lines: list[str] = []
    judgment, likelihood = "", None
    for item in as_list(sections.get("hidden_insights")):
        if isinstance(item, Mapping) and clean_text(item.get("insight") or item.get("statement")):
            judgment = clean_text(item.get("insight") or item.get("statement"))
            meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
            assess = item.get("likelihood_assessment") or meta.get("likelihood_assessment") or {}
            likelihood = icd203(assess.get("label")) if isinstance(assess, Mapping) else None
            break
    briefing = sections.get("editorial_briefing") if isinstance(sections.get("editorial_briefing"), Mapping) else {}
    if not judgment:
        ranked = sorted((i for i in as_list(briefing.get("implications")) if isinstance(i, Mapping)),
                        key=lambda i: {"leverage": 0, "precedent": 1, "incentive": 2}.get(enum_text(i.get("basis")), 3))
        judgment = clean_text(ranked[0].get("text")) if ranked else ""
    if not judgment:
        lab = sections.get("strategic_hypotheses") if isinstance(sections.get("strategic_hypotheses"), Mapping) else {}
        verified = [i for i in as_list(lab.get("verified")) if isinstance(i, Mapping)]
        judgment = clean_text((verified[0].get("statement") or verified[0].get("thesis"))) if verified else ""
    if not judgment:
        return []
    lines.append("**Bottom line:** " + _markdown_safe(judgment)
                 + (f" *Likelihood: {likelihood['text']}.*" if likelihood else ""))
    moves = sections.get("actor_moves") if isinstance(sections.get("actor_moves"), Mapping) else {}
    for actor in as_list(moves.get("actors")):
        choice = actor.get("choice") if isinstance(actor, Mapping) and isinstance(actor.get("choice"), Mapping) else {}
        if clean_text(choice.get("move")):
            lines.append(f"**What to do next ({_markdown_safe(actor.get('actor'))}):** " + _markdown_safe(choice.get("move")))
            break
    watch = [clean_text(w.get("signal") if isinstance(w, Mapping) else w) for w in as_list(sections.get("what_to_watch"))]
    watch = [w for w in watch if w]
    if watch:
        lines.append("**Watch for:** " + _markdown_safe(watch[0]))
    return lines


def render_editorial_briefing(sections: Mapping[str, Any]) -> None:
    """v6.17 always-present section: briefing, forward-looking implications, analogies."""
    if "editorial_briefing" not in sections:
        return  # report made before v6.17
    briefing = sections.get("editorial_briefing")
    if not isinstance(briefing, Mapping):
        briefing = {}
    sources: dict[str, Mapping[str, Any]] = {}
    extra_sources = briefing.get("sources") if isinstance(briefing.get("sources"), Mapping) else {}
    for source_id, ref in extra_sources.items():
        if isinstance(ref, Mapping):
            sources[clean_text(source_id)] = ref
    for development in as_list(sections.get("developments_to_watch")):
        for ref in as_list(development.get("sources") if isinstance(development, Mapping) else []):
            if isinstance(ref, Mapping):
                sources[clean_text(ref.get("source_id"))] = ref
    paragraphs = [p for p in as_list(briefing.get("paragraphs")) if isinstance(p, list) and p]
    implications = [item for item in as_list(briefing.get("implications")) if isinstance(item, Mapping)]
    analogies = [item for item in as_list(briefing.get("analogies")) if isinstance(item, Mapping)]
    st.subheader("Briefing")
    for line in bottom_line_lines(sections):
        st.markdown(line)
    if not paragraphs and not clean_text(briefing.get("headline")) and not implications and not analogies:
        st.info("No analytical briefing could be produced from the admitted source statements in this run. "
                "The event landscape below shows everything that was found.")
        st.divider()
        return
    if clean_text(briefing.get("headline")):
        st.markdown("### " + _markdown_safe(briefing.get("headline")))
    for paragraph in paragraphs:
        text = " ".join(_markdown_safe(s.get("text")) for s in paragraph if isinstance(s, Mapping))
        cites = [c for s in paragraph if isinstance(s, Mapping) for c in as_list(s.get("citations"))]
        meta = _briefing_meta(cites, sources)
        st.markdown(text + (f"  \n_{meta}_" if meta else ""))
    if briefing.get("mode") == "source_statements_only":
        st.caption("Shown as source statements only; the analysis step was unavailable in this run.")
    elif briefing.get("mode") == "checked_analysis":
        removed = int(briefing.get("sentences_removed_by_check") or 0)
        st.caption("Each sentence was checked against its cited sources"
                   + (f"; {removed} that did not pass were removed." if removed else "."))
    st.markdown("#### Forward-looking implications (analysis, not reported fact)")
    if implications:
        for item in implications:
            basis = enum_text(item.get("basis"))
            label = {"precedent": "**Precedent:** ", "leverage": "**Leverage:** ",
                     "incentive": "**Policy / incentive fit:** "}.get(basis, "**Trend:** ")
            line = "- " + label + _markdown_safe(item.get("text"))
            extra = []
            # v6.21.1: a reasoning step no source states is shown as an assumption.
            assumed = set(as_list(item.get("assumption_fields")))

            def tag(field: str) -> str:
                return " (assumption)" if field in assumed else ""
            case = item.get("case") if isinstance(item.get("case"), Mapping) else {}
            if basis == "leverage" and clean_text(item.get("holder")):
                extra.append(_markdown_safe(item.get("holder")) + " → " + _markdown_safe(item.get("counterparty"))
                             + " via " + _markdown_safe(item.get("leverage_source"))
                             + "; how: " + _markdown_safe(item.get("mechanism")) + tag("mechanism"))
                if clean_text(item.get("counterparty_alternatives")):   # v6.36.4: the leverage test
                    extra.append(_markdown_safe(item.get("counterparty")) + "'s alternatives: "
                                 + _markdown_safe(item.get("counterparty_alternatives"))
                                 + tag("counterparty_alternatives"))
                if clean_text(item.get("holder_dependence")):
                    extra.append("what " + _markdown_safe(item.get("holder")) + " needs back: "
                                 + _markdown_safe(item.get("holder_dependence")) + tag("holder_dependence"))
            if basis == "incentive" and clean_text(item.get("actor")):
                extra.append("rule: " + _markdown_safe(item.get("policy_or_regulation"))
                             + "; why it matters to " + _markdown_safe(item.get("actor")) + ": "
                             + _markdown_safe(item.get("company_relevance"))
                             + "; effect: " + _markdown_safe(item.get("economic_or_strategic_effect"))
                             + tag("economic_or_strategic_effect")
                             + "; move: " + _markdown_safe(item.get("attractive_move")) + tag("attractive_move"))
                # v6.36.3 (GPT review): the counterparty, what changes for it and - only for a
                # displacement claim - who gains over whom, each with its assumption label.
                if clean_text(item.get("counterparty")):
                    extra.append("acts on " + _markdown_safe(item.get("counterparty")) + ": "
                                 + _markdown_safe(item.get("counterparty_consequence"))
                                 + tag("counterparty_consequence"))
                if clean_text(item.get("who_loses")):
                    extra.append(_markdown_safe(item.get("who_gains") or item.get("actor")) + " gains position over "
                                 + _markdown_safe(item.get("who_loses")) + tag("position_shift"))

            if clean_text(item.get("conditions")):
                extra.append("could be wrong if: " + _markdown_safe(item.get("conditions")) + tag("conditions"))
            # v6.36.3: no assumption label may be lost - any assumed step not shown above is listed.
            unshown = [f for f in assumed if f not in IMPLICATION_FIELDS_SHOWN.get(basis, set()) | {"conditions"}]
            if unshown:
                extra.append("not backed by the sources, shown as assumptions: "
                             + "; ".join(_markdown_safe(clean_text(item.get(f)) or f.replace("_", " "))
                                         for f in sorted(unshown)))
            rate = item.get("base_rate") if isinstance(item.get("base_rate"), Mapping) else {}
            if basis == "precedent" and rate:   # v6.36.5: a base rate, not one anecdote
                similar = as_list(rate.get("similar_case_ids"))
                if len(similar) >= 2 and rate.get("stated"):
                    hits = as_list(rate.get("outcome_case_ids"))
                    # v6.36.6 (reference-class forecasting needs a class "broad enough to be statistically
                    # meaningful"): these are the few cases two searches found, so the count is labelled as such.
                    extra.append(f"{len(hits)} of {len(similar)} similar past cases found by search ended this way"
                                 + (f" ({', '.join(_markdown_safe(h) for h in hits)})" if hits else "")
                                 + tag("base_rate")
                                 + " - a small sample found by search, not a full base rate; indicative only")
                else:
                    extra.append("one past case only - no base rate")
            if basis == "precedent" and case:
                if clean_text(case.get("difference")):
                    extra.append("key difference: " + _markdown_safe(case.get("difference")))
                url = clean_text(case.get("source_url"))
                case_text = f"{case.get('year')}: " + _markdown_safe(case.get("text"))[:220]
                extra.append("earlier case " + (f"[{case_text}]({url})" if url.startswith(("http://", "https://"))
                                                else case_text))
            if clean_text(item.get("horizon")):
                extra.append("horizon: " + _markdown_safe(item.get("horizon")))
            if clean_text(item.get("watch_for")):
                extra.append("watch for: " + _markdown_safe(item.get("watch_for")))
            meta = _briefing_meta(item.get("citations"), sources)
            if meta:
                extra.append("based on: " + meta)
            confirmed = corroboration_note(item.get("fact_corroboration"), sources)
            if confirmed:   # v6.36.6
                extra.append(confirmed)
            experts = _briefing_meta(item.get("expert_citations"), citation_sources(item.get("expert_citations")))
            if experts:  # v6.30.2: backed analysis that published experts also argue
                extra.append("experts or organisations also argue this: " + experts)
            st.markdown(line + ("  \n  _" + " · ".join(extra) + "_" if extra else ""))
    else:
        st.caption("No implication beyond what the headlines and reports already say passed the checks this run.")
    # v6.21.5: implications a headline reader would already expect, or that
    # sources already report, are shown separately and labelled.
    expected = [i for i in as_list(briefing.get("expected_implications")) if isinstance(i, Mapping)]
    if expected:
        st.markdown("**Also backed by the sources, but widely expected** (already implied by the headlines "
                    "or already reported):")
        for item in expected:
            note = (" *(experts already say this)*"
                    if "already_in_expert_commentary" in as_list(item.get("novelty_reasons")) else "")
            meta = _briefing_meta(item.get("citations"), sources)  # v6.30.2: with citations
            st.markdown("- " + _markdown_safe(item.get("text")) + note + (f"  \n  _based on: {meta}_" if meta else ""))
    fit = briefing.get("policy_fit") if isinstance(briefing.get("policy_fit"), Mapping) else {}
    if fit.get("advised_organisation_addressed") is False:   # v6.36.1: said plainly, not hidden
        st.caption(f"No leverage or rule-based implication about {_markdown_safe(fit.get('advised_organisation'))} "
                   "passed this run's checks.")
    if as_list(fit.get("compliance_moves_rejected")):
        st.caption(f"{len(as_list(fit.get('compliance_moves_rejected')))} rule-based implication(s) removed because the "
                   "'move' was only to comply with the rule.")
    # v6.36.4: every structural filter says how much it removed, so a thin report can be diagnosed.
    if as_list(fit.get("leverage_rejected")):
        st.caption(f"{len(as_list(fit.get('leverage_rejected')))} leverage implication(s) removed because they did not "
                   "state the counterparty's alternatives or what the holder needs back (the leverage test).")
    if as_list(fit.get("position_rejected")):
        st.caption(f"{len(as_list(fit.get('position_rejected')))} rule-based implication(s) removed because they did not "
                   "name a specific counterparty and what changes for it (or the rival, for a displacement claim).")
    render_expert_commentary(briefing)
    render_actor_moves(sections)
    render_forecast_followups(sections)
    if analogies:
        st.markdown("#### Historical analogy")
        for item in analogies:
            case = item.get("case") if isinstance(item.get("case"), Mapping) else {}
            url = clean_text(case.get("source_url"))
            year = clean_text(case.get("year"))
            head = _markdown_safe(item.get("comparison"))
            st.markdown("- " + head + (f" ({year})" if year else "")
                        + (f" [source]({url})" if url.startswith(("http://", "https://")) else ""))
            if clean_text(item.get("difference")):
                st.caption("Key difference: " + _markdown_safe(item.get("difference")))
            if clean_text(item.get("why_it_may_mislead")):   # v6.36
                st.caption("Why it may mislead (analysis): " + _markdown_safe(item.get("why_it_may_mislead")))
    st.divider()


def render_forecast_followups(sections: Mapping[str, Any]) -> None:
    """v6.20.5: earlier runs' forecasts checked against this run's new sources."""
    followups = sections.get("forecast_followups")
    if not isinstance(followups, Mapping) or not followups:
        return
    summary = followups.get("summary") if isinstance(followups.get("summary"), Mapping) else {}
    resolved = [r for r in as_list(followups.get("resolved")) if isinstance(r, Mapping)]
    st.markdown("#### Follow-ups on earlier forecasts")
    if not int(summary.get("open_before") or 0):
        st.caption("No earlier forecasts to follow up yet. This run's implications have been recorded "
                   "and will be checked against later runs' news.")
        return
    labels = {"observed": "**Signal reported:** ", "contradicted": "**Contradicted:** ",
              "expired": "**Time frame passed, not reported:** "}
    for item in resolved:
        status = enum_text(item.get("status"))
        line = ("- " + labels.get(status, "") + _markdown_safe(item.get("implication"))
                + f"  \n  _forecast on {clean_text(item.get('made_on'))}; watch for: "
                + _markdown_safe(item.get("watch_for")) + "_")
        st.markdown(line)
        for ev in as_list(item.get("evidence"))[:2]:
            if isinstance(ev, Mapping):
                source = clean_text(ev.get("source")) or clean_text(ev.get("source_id")) or "source"
                url = clean_text(ev.get("source_url"))
                source_display = (f"[{_markdown_safe(source)}]({url})"
                                  if url.startswith(("http://", "https://"))
                                  else _markdown_safe(source))
                st.caption(f"{clean_text(ev.get('date'))} · {source_display}: "
                           + _markdown_safe(ev.get("text"))[:300])
    still = int(summary.get("still_open") or 0)
    record = followups.get("track_record") if isinstance(followups.get("track_record"), Mapping) else {}
    note = f"{still} earlier forecast(s) still open; their signals were not reported in this run's sources."
    if record.get("decided"):
        share = record.get("observed_share")
        note += (f" Track record so far: {record.get('decided')} decided"
                 + (f", {int(round(float(share) * 100))}% of signals later reported." if share is not None else "."))
    if not resolved:
        note = "No earlier forecast was resolved by this run's sources. " + note
    st.caption(note)


def _markdown_safe(text: Any) -> str:
    return clean_text(text).replace("[", "(").replace("]", ")")


def render_development(item: Mapping[str, Any], *, expanded: bool = False) -> None:
    """One development: source statements with dates and sources, then what to watch."""
    title = _markdown_safe(item.get("title")) or "Development"
    events = len(as_list(item.get("event_ids")))
    found = int(item.get("events_found_by_follow_up_search") or 0)
    kind = (
        f"{events} related events" if enum_text(item.get("kind")) == "shared_development" else "single event"
    ) + (f", {found} found by follow-up search" if found else "")
    sources = {
        clean_text(ref.get("source_id")): ref
        for ref in as_list(item.get("sources")) if isinstance(ref, Mapping)
    }
    with st.expander(f"{title} ({kind})", expanded=expanded):
        actors = [clean_text(actor) for actor in as_list(item.get("actors")) if clean_text(actor)]
        if actors:
            st.caption("Who: " + ", ".join(actors))
        st.markdown("**What the sources report**")
        for fact in as_list(item.get("facts")):
            if not isinstance(fact, Mapping):
                continue
            ref = sources.get(clean_text(fact.get("source_id")), {})
            label = _markdown_safe(ref.get("publisher") or ref.get("title")) or clean_text(fact.get("source_id"))
            url = clean_text(ref.get("url"))
            source = f"[{label}]({url})" if url.startswith(("http://", "https://")) else label
            date = clean_text(fact.get("date"))[:10]
            meta = " · ".join(part for part in (date, source) if part)
            st.markdown("- " + _markdown_safe(fact.get("text")) + (f"  \n  _{meta}_" if meta else ""))
        watch = [clean_text(entry) for entry in as_list(item.get("what_to_watch")) if clean_text(entry)]
        if watch:
            st.markdown("**What to watch**")
            for entry in watch:
                st.markdown("- " + _markdown_safe(entry))


# ---------------------------------------------------------------------------
# Claim-support check (v6.13)
# ---------------------------------------------------------------------------


CLAIM_CHECK_LABELS = {
    "premise_not_supported_by_cited_evidence": "a premise is not stated by its cited source",
    "mechanism_step_not_supported_by_cited_evidence": "a mechanism step is not backed by the cited sources",
    "conclusion_not_supported_by_cited_evidence": "the conclusion is not backed by the cited sources",
    "connection_not_supported_by_cited_evidence": "a connection is not backed by the cited sources",
    "claim_contradicted_by_cited_evidence": "a cited source contradicts a claim",
    "no_conclusion_claim_checked": "no conclusion could be checked",
    "grounding_unavailable": "the claim check could not run",
    "final_quality_insufficient_evidence": "too little evidence",
    "conclusion_restates_sources_not_a_hidden_insight": "the sources already state the conclusion, so it is not a hidden insight",
    "conclusion_not_backed_by_two_independent_sources": "the conclusion is backed by fewer than two independent sources",
    "mechanism_step_not_backed_by_two_independent_sources": "a mechanism step is backed by fewer than two independent sources",
    "forecast_already_answered_by_evidence": "its forecast had already happened according to the sources",
}


def claim_check_label(reason: Any) -> str:
    """Plain-language label for a claim-check reason code."""
    code = clean_text(reason)
    for prefix, lead in (("after_display_check:", "after unsupported text was removed, "),
                         ("claim_support_gate:", "")):
        if code.startswith(prefix):
            return lead + claim_check_label(code[len(prefix):])
    if code in CLAIM_CHECK_LABELS:
        return CLAIM_CHECK_LABELS[code]
    if code.startswith("final_wording_research_incomplete"):
        return "the search for contrary evidence on the final wording could not be completed"
    if code.startswith("final_quality_"):
        return "quality too low (" + code[len("final_quality_"):].replace("_", " ") + ")"
    return code.replace("_", " ")


def explanatory_fallback_lines(report: Mapping[str, Any]) -> list[str]:
    """13 Nov 2026: markdown lines for the facts shown when no insight was released."""
    metadata = report_value(report, "analysis_metadata", {}) or report_sections(report).get("analysis_metadata")
    gate = metadata.get("claim_support_gate") if isinstance(metadata, Mapping) else None
    fallback = gate.get("explanatory_fallback") if isinstance(gate, Mapping) else None
    if not isinstance(fallback, Mapping):
        return []
    lines = []
    for fact in as_list(fallback.get("facts")):
        if not isinstance(fact, Mapping) or not clean_text(fact.get("text")):
            continue
        cited = []
        for source in as_list(fact.get("sources")):
            if not isinstance(source, Mapping):
                continue
            name = clean_text(source.get("publisher")) or clean_text(source.get("title")) or clean_text(source.get("source_id"))
            url = clean_text(source.get("url"))
            if name:
                cited.append(f"[{name}]({url})" if url.startswith("http") else name)
        lines.append("- " + clean_text(fact.get("text")) + (" (" + "; ".join(cited) + ")" if cited else ""))
    if not lines:
        return []
    return ["**" + (clean_text(fallback.get("label")) or "Explanatory - what the cited sources establish.") + "**"] + lines


def render_run_metrics(report: Mapping[str, Any]) -> None:
    """v13.13: this run's measured record (services/run_metrics.py), so runs can be compared."""
    metadata = report_value(report, "analysis_metadata", {}) or report_sections(report).get("analysis_metadata")
    metrics = metadata.get("run_metrics") if isinstance(metadata, Mapping) else None
    if not isinstance(metrics, Mapping):
        return
    from services import run_metrics
    grounding = metrics.get("grounding") if isinstance(metrics.get("grounding"), Mapping) else {}
    funnel = metrics.get("insight_funnel") if isinstance(metrics.get("insight_funnel"), Mapping) else {}
    retrieval = metrics.get("retrieval") if isinstance(metrics.get("retrieval"), Mapping) else {}
    cost = metrics.get("cost") if isinstance(metrics.get("cost"), Mapping) else {}

    def pct(value: Any) -> str:
        return f"{value:.0%}" if isinstance(value, (int, float)) else "n/a"
    with st.expander("Run metrics (how this run measured up)", expanded=False):
        cols = st.columns(5)
        cols[0].metric("Insights released", f"{funnel.get('insights_released', 0)} / {funnel.get('candidates_checked', 0)}")
        cols[1].metric("Claim support", pct(grounding.get("claim_support_rate")))
        cols[2].metric("Citation coverage", pct(grounding.get("citation_coverage")))
        cols[3].metric("Past cases found", retrieval.get("past_cases_found", 0))
        cols[4].metric("Gemini calls", cost.get("gemini_calls") if cost.get("gemini_calls") is not None else "n/a")
        for line in run_metrics.summary_lines(metrics):
            st.markdown("- " + _markdown_safe(line))
        render_quality_trend()
        st.caption("Claim support: share of the released insights' claims that their cited sources support "
                   "(RAGAS faithfulness). Citation coverage: share of claims citing at least one source (ALCE). "
                   "Compare runs with `python -m tools.run_quality --last 5`.")


def render_quality_trend() -> None:
    """v13.31: is insight quality improving? The quality scorecard of the last runs (services/quality_scorecard.py)."""
    try:
        from services import quality_scorecard
        rows = [r for r in quality_scorecard.history(last=20) if r.get("candidates") or r.get("claim_check") not in (None, "0/0")]
    except Exception:
        return
    if not rows:
        return
    st.markdown("**Insight quality over runs** (share of the code-checkable 'at par' items each candidate meets; "
                "'at par' itself needs the blind test in tools/blind_pairs.py)")
    import pandas as pd
    frame = pd.DataFrame([{"run": str(r.get("created_at"))[:16], "mean rubric": r.get("mean_rubric_score"),
                           "meet every item": r.get("share_meeting_every_item"),
                           "original insights released": r.get("original_insights_released"),
                           "passed the claim check": int(str(r.get("claim_check") or "0/0").split("/")[0])}
                          for r in rows]).set_index("run")
    st.line_chart(frame[["mean rubric", "meet every item"]])
    st.bar_chart(frame[["original insights released", "passed the claim check"]])
    latest = rows[-1].get("item_pass_rates") or {}
    st.caption("Latest run, items passed: " + ", ".join(f"{k} {v:.0%}" for k, v in latest.items() if v is not None))


VARIANT_NEEDS = {
    "no_number": "a number from the sources",
    "no_named_actor": "a named company, agency or person",
    "no_dated_call": "a dated yes/no call that can be checked",
    "restates_consensus": "something the coverage does not already say",
    "premortem_failure_already_in_evidence": "an answer to a failure reason already in the evidence",
    "no_premises": "facts from the sources (it cites none)",
    "ranked_below_slot_top": "a check of its own: it ranked below the story's top two, which went to the claim check",
    "routine_call": "a forecast that could turn out wrong (its call is a routine step that almost always happens)",
    # v13.29 (research report of 22 Nov, P1, P2, P4)
    "no_variant_perception": "the consensus it departs from, the fact the consensus misses, and the chain between them",
    "consensus_not_quoted": "the consensus it departs from, quoted exactly",
    "overlooked_fact_missing": "the one fact from this story that the consensus does not use",
    "overlooked_fact_used_by_consensus": "a fact the coverage has NOT already used",
    "overlooked_fact_off_story": "an overlooked fact from this story, not a run-wide figure",
    "mechanism_chain_too_short": "at least two cited steps from the fact to the conclusion",
    "overlooked_fact_not_in_chain": "its overlooked fact inside the argument, not beside it",
    "actor_not_in_chain": "the actor whose behaviour changes, inside the argument",
    "no_rival_hypothesis": "the strongest other explanation",
    "no_load_bearing_assumption": "the assumption that, if false, breaks it",
    "forecast_not_uncertain": "a forecast that is genuinely uncertain (20-80% before the insight)",
    "forecast_not_diagnostic": "a forecast much more likely if the insight is right than if it is wrong",
    "number_decorative": "a number the argument depends on (its conclusion holds without it)",
    "near_copy_of_existing": "something not already said (it is nearly a copy of published analysis or an earlier insight)",
    "model_predictable": "something other AI models would not write from the headline alone (v13.36 predictability check)",
    "no_primary_authority": "a step resting on the filing, statute or issuer's own record, not news or commentary",
    # v13.39 (research report of 7 Dec): each story type's own primary document, checked by code
    "date_not_in_primary": "dates that match the cited rule or notice (publication, effective or comment-close date)",
    "section_not_in_primary": "article or section numbers that exist in the cited document",
    "eccn_not_in_rule": "export classification codes (ECCNs) that appear in the cited rule",
    "number_not_in_filing": "figures that match an XBRL fact or the filing's text (within 0.5%)",
    "percent_not_in_filing": "percentages found in the filing or computed by code",
    "number_not_in_primary": "figures found in the cited card, paper, price page or rule",
    "entity_not_on_list": "a party called listed only when a cited list record names it",
    "price_not_in_snapshot": "prices as on the stored price page or card",
    "benchmark_not_in_primary": "benchmark scores as in the cited card or paper",
    "snapshot_missing": "a price page or card the app stored with hash and date",
    "note_heading_missing": "the filing note a lease or guarantee claim comes from",
    "arithmetic_wrong": "arithmetic that checks out",
    "analysis_as_fact": "the filing or statute itself, not a law-firm or policy analysis of it",
    "cites_unknown_record": "citations to records that exist in this story",
    "deadline_beyond_horizon": "a forecast deadline within the allowed horizon",
    "story_inputs_degraded": "the story's inputs (its filings were found but not read, or no consensus)",
    "contradicted_by_source": "a correction: one of its sources says otherwise",
    "case_not_in_library": "a past case from the curated library (it cited one from memory)",
    "no_disanalogy": "where its past case differs from this story",
    "forecast_scheduled_event": "a forecast of what a scheduled event decides, not whether it happens",
    # v13.32 (research report of 23 Nov)
    "analogy_table_incomplete": "at least two past cases from the library, each with what it shares and where it differs",
    "no_contrast": "a sentence saying how this differs from its precedents (\"Unlike ..., ...\")",
    "legal_chain_incomplete": "the legal mechanism: the statute, the remedy asked for, and the step a court must accept between them",
    "legal_quote_not_in_source": "the statute and the remedy quoted word for word from a source",
    "no_forecast_probability": "a probability for its forecast, starting from the outside view",
    "no_prior_relation": "whether it extends, corrects or contradicts the app's earlier thesis",
}


def variant_need(code: Any) -> str:
    """v13.25: what a dropped draft needs, in plain words."""
    code = clean_text(code)
    if code in VARIANT_NEEDS:
        return VARIANT_NEEDS[code]
    if code.startswith("link_unquoted:") or code.startswith("link_quote_not_in_source:"):
        return "the source's own words for step " + code.split(":", 1)[1] + " of its argument"
    if code.startswith("link_not_connected:"):
        return "a record that connects steps " + code.split(":", 1)[1] + " (the facts only sit side by side)"
    if code.startswith("number_not_in_chain:"):
        return "a number the argument uses (" + code.split(":", 1)[1] + " is in none of its cited steps)"
    if code.startswith("number_off_story:"):
        return "a number from its own story (" + code.split(":", 1)[1] + " comes from a record about something else)"
    if code.startswith("call_horizon_"):
        days = code[len("call_horizon_"):].split("_")[0]
        try:
            from services.variant_view import MAX_HORIZON_DAYS as _max_days
        except Exception:
            _max_days = 180
        return f"a call due within 7 to {_max_days} days (its call is {days} days out)"
    if code.startswith("thesis_") and code.endswith("_words"):
        return "a main claim of at most 25 words (it has " + code[len("thesis_"):-len("_words")] + ")"
    if code.startswith("premise_") and "_quote_" in code:
        return "fact " + code.split("_")[1] + " quoted word for word from a source"
    if code.startswith("premise_") and code.endswith("_uncited"):
        return "a source for fact " + code.split("_")[1]
    if code.startswith("jargon"):
        return "plain words instead of labels (" + code.split(":", 1)[-1].replace("_", " ") + ")"
    return code.replace("_", " ")


def draft_variants(gate: Mapping[str, Any]) -> list[dict[str, Any]]:
    """v13.25: drafts the exploration stages dropped before the claim check, with what each needs."""
    out = []
    exploration = gate.get("exploration") if isinstance(gate.get("exploration"), Mapping) else {}
    for combo in as_list(exploration.get("combinations")):
        if not isinstance(combo, Mapping):
            continue
        for item in as_list(combo.get("variant_dropped")):
            if isinstance(item, Mapping) and clean_text(item.get("insight")):
                needs = [variant_need(code) for code in as_list(item.get("problems")) if clean_text(code)]
                out.append({"insight": clean_text(item.get("insight")), "needs": needs or ["not recorded"]})
    return out


IDEA_STATUS_NAMES = {"released": "Released", "held_back": "Held back by a check", "draft": "Draft",
                     "not_checked": "Not yet checked", "earlier_best": "Best earlier idea on this story"}


def render_idea_list(report: Mapping[str, Any]) -> None:
    """v13.45 (owner requirements 1-5): every idea the run wrote, from every story, in one ranked list - problems as
    labels, untraceable quotes or numbers last, the ranking model's agreement on unseen ratings, and the best
    earlier idea per story kept until a newer one is rated higher."""
    metadata = report_value(report, "analysis_metadata", {}) or report_sections(report).get("analysis_metadata")
    gate = metadata.get("claim_support_gate") if isinstance(metadata, Mapping) else None
    result = gate.get("idea_list") if isinstance(gate, Mapping) else None
    if not isinstance(result, Mapping) or not as_list(result.get("ideas")):
        return
    st.markdown(f"### All ideas this run, ranked ({result.get('total', 0)})")
    st.caption(clean_text(result.get("ranking_line")))
    if result.get("beyond_limit"):
        st.caption(f"{result['beyond_limit']} more beyond the list limit of {result.get('limit')} "
                   "(EVENT_INTELLIGENCE_IDEA_LIST_MAX).")
    for item in as_list(result.get("ideas")):
        if not isinstance(item, Mapping):
            continue
        quality = item.get("quality")
        head = (f"**#{item.get('rank')}** · {IDEA_STATUS_NAMES.get(item.get('status'), item.get('status'))}"
                + (f" · quality {quality:.2f}" if isinstance(quality, (int, float)) else ""))
        st.markdown(head + "  \n" + clean_text(item.get("insight")))
        if item.get("forecast"):
            st.caption("Forecast: " + clean_text(item.get("forecast")))
        labels = [clean_text(l) for l in as_list(item.get("labels")) if clean_text(l)]
        if labels:
            st.caption("Labels: " + "; ".join(variant_need(l) if "_" in l and " " not in l else l for l in labels[:8]))
        if item.get("story"):
            st.caption("Story: " + clean_text(item.get("story"))[:160])
    st.caption("Rate these with python tools/rate_insights.py - the next run's ranking and writer use each rating.")


def render_claim_support_check(
    report: Mapping[str, Any],
) -> None:
    """What the v6.13 claim check did: candidates tried, why rejected, what was removed."""
    metadata = report_value(report, "analysis_metadata", {}) or report_sections(report).get("analysis_metadata")
    if not isinstance(metadata, Mapping):
        return
    gate = metadata.get("claim_support_gate")
    if not isinstance(gate, Mapping):
        return
    attempts = [item for item in as_list(gate.get("attempts")) if isinstance(item, Mapping)]
    if not attempts:
        return
    released = [item for item in attempts if item.get("passed") or item.get("released_as")]
    if released:
        item = released[-1]
        notes = item.get("release_notes") if isinstance(item.get("release_notes"), Mapping) else {}
        removed = len(as_list(notes.get("pruned_second_order_sentences")))
        uncited = len(as_list(notes.get("alternatives_uncited")))
        parts = [
            f"{item.get('core_claims_passed')}/{item.get('core_claims')} premises, mechanism steps "
            "and conclusion sentences backed by their cited sources"
        ]
        if removed:
            parts.append(f"{removed} unsupported second-order sentence(s) removed")
        if uncited:
            parts.append(f"{uncited} alternative explanation(s) shown without a source that did not state them")
        if item.get("released_as") == "verified_connection":
            parts.append("released as a verified connection, not a hidden insight")
        elif len(attempts) > 1:
            parts.append(f"released on attempt {len(attempts)} of {len(attempts)}")
        st.caption("Claim check: " + "; ".join(parts) + ".")
    # v13.25 (22 Nov 2026): these are DRAFT insights - written by the run, held back by a check - shown so
    # they can be made better. Open by default unless an ORIGINAL insight was released (a source-backed
    # fallback finding used to fold them away: RUN-ACC0E1ED's 7 candidates were hidden that way).
    original = [item for item in attempts if item.get("passed") and item.get("released_as") != "source_backed"]
    title = ("Draft insights - written by this run, not verified, and what each one needs"
             if not original else "Other draft insights checked")
    rejected = [item for item in attempts if not item.get("passed") and not item.get("released_as")]
    dropped = [d for d in draft_variants(gate)]
    if not rejected and not dropped:
        return
    with st.expander(title, expanded=not original):
        st.caption("Not shown as insights: each failed a check named below. They are kept so the next step "
                   "(more evidence, a second story, a dated call) can be seen.")
        for number, item in enumerate(rejected, start=1):
            reasons = [
                claim_check_label(reason)
                for reason in as_list(item.get("reasons"))
                if clean_text(reason)
            ]
            st.markdown(
                f"**{number}. ({clean_text(item.get('origin')) or 'candidate'})** "
                + clean_text(item.get("insight"))
            )
            if reasons:
                st.caption("Not released: " + "; ".join(reasons))
            for failed in as_list(item.get("failed_claims"))[:6]:
                if not isinstance(failed, Mapping):
                    continue
                detail = "; ".join(
                    clean_text(part) for part in as_list(failed.get("unsupported_parts"))[:1]
                    if clean_text(part)
                )
                st.markdown(
                    "- "
                    + clean_text(failed.get("claim_text"))
                    + (f" — *{detail}*" if detail else "")
                )
        for number, draft in enumerate(dropped, start=len(rejected) + 1):
            st.markdown(f"**{number}. (draft, dropped before the claim check)** " + clean_text(draft["insight"]))
            st.caption("Needs: " + "; ".join(draft["needs"]))
        stopped = clean_text(gate.get("stopped"))
        if stopped and not released:
            st.caption(
                "Stopped: "
                + {"retry_limit": "retry limit reached", "time_budget": "not enough run time left"}.get(stopped, stopped)
                + "."
            )


# ---------------------------------------------------------------------------
# Evidence trail
# ---------------------------------------------------------------------------


def render_evidence_trail(
    trail: Any,
    *,
    report: Mapping[
        str,
        Any,
    ],
    actor_id: str,
    session_id_value: str,
    telemetry: TelemetryService,
) -> None:
    """
    We deliberately use an explicit toggle rather than merely
    rendering a Streamlit tab.

    Streamlit executes all tabs during a rerun, so tab rendering
    itself would NOT prove that the user opened the evidence trail.

    The toggle gives us a genuine measurable interaction.
    """

    show = st.toggle(
        "Show evidence trail",
        value=False,
        key=(
            "show_evidence::"
            + clean_text(
                report.get(
                    "report_id"
                )
            )
        ),
    )

    if not show:
        st.caption(
            "Open the evidence trail to inspect "
            "the evidence behind the report."
        )
        return

    record_ui_event(
        telemetry,
        event_type=(
            "evidence_trail_opened"
        ),
        report=report,
        actor_id=actor_id,
        session_id_value=(
            session_id_value
        ),
        once_per_session=True,
    )

    if not trail:
        st.caption(
            "No evidence trail is available."
        )
        return

    if isinstance(
        trail,
        Mapping,
    ):
        entries = list(
            trail.items()
        )

    else:
        entries = []

        for index, item in enumerate(
            as_list(
                trail
            ),
            start=1,
        ):
            if isinstance(
                item,
                Mapping,
            ):
                evidence_id = (
                    clean_text(
                        item.get(
                            "evidence_id"
                        )
                        or item.get(
                            "id"
                        )
                    )
                )

                entries.append(
                    (
                        evidence_id
                        or (
                            f"Evidence {index}"
                        ),
                        item,
                    )
                )

            else:
                entries.append(
                    (
                        f"Evidence {index}",
                        item,
                    )
                )

    for evidence_id, details in entries:
        with st.expander(
            clean_text(
                evidence_id
            )
            or "Evidence"
        ):
            if not isinstance(
                details,
                Mapping,
            ):
                st.write(
                    details
                )
                continue

            source = clean_text(
                details.get(
                    "source_name"
                )
                or details.get(
                    "source"
                )
                or details.get(
                    "source_id"
                )
            )

            snippet = clean_text(
                details.get(
                    "snippet"
                )
                or details.get(
                    "evidence_snippet"
                )
                or details.get(
                    "text"
                )
                or details.get(
                    "claim"
                )
            )

            url = clean_text(
                details.get(
                    "canonical_url"
                )
                or details.get(
                    "source_url"
                )
                or details.get(
                    "url"
                )
            )

            role = clean_text(
                details.get(
                    "evidence_role"
                )
                or details.get(
                    "role"
                )
            )

            if source:
                st.write(
                    f"**Source:** {source}"
                )

            if role:
                st.caption(
                    "Evidence role: "
                    + role.replace(
                        "_",
                        " ",
                    ).title()
                )

            if snippet:
                st.write(
                    snippet
                )

            if url:
                st.link_button(
                    "Open source",
                    url,
                )


# ---------------------------------------------------------------------------
# Report feedback
# ---------------------------------------------------------------------------


def render_report_feedback(
    *,
    report: Mapping[
        str,
        Any,
    ],
    actor_id: str,
    session_id_value: str,
    feedback_service: UserFeedbackService,
    feedback_journal: LocalFeedbackJournal,
    telemetry: TelemetryService,
) -> None:
    report_id = clean_text(
        report.get(
            "report_id"
        )
    )

    st.divider()
    st.subheader(
        "Feedback"
    )

    latest = (
        feedback_journal
        .latest_rating(
            actor_id=actor_id,
            report_id=report_id,
            feedback_scope=(
                "report"
            ),
            insight_id="",
        )
    )

    st.write(
        "**Was this report useful?**"
    )

    (
        col_like,
        col_dislike,
        col_status,
    ) = st.columns(
        [
            1,
            1,
            5,
        ]
    )

    with col_like:
        if st.button(
            "👍",
            key=(
                f"report_like::{report_id}"
            ),
        ):
            submit_feedback_event(
                report=report,
                actor_id=actor_id,
                session_id_value=(
                    session_id_value
                ),
                feedback_service=(
                    feedback_service
                ),
                feedback_journal=(
                    feedback_journal
                ),
                telemetry=telemetry,
                feedback_scope=(
                    "report"
                ),
                rating_label="like",
            )

            st.rerun()

    with col_dislike:
        if st.button(
            "👎",
            key=(
                f"report_dislike::{report_id}"
            ),
        ):
            submit_feedback_event(
                report=report,
                actor_id=actor_id,
                session_id_value=(
                    session_id_value
                ),
                feedback_service=(
                    feedback_service
                ),
                feedback_journal=(
                    feedback_journal
                ),
                telemetry=telemetry,
                feedback_scope=(
                    "report"
                ),
                rating_label=(
                    "dislike"
                ),
            )

            st.rerun()

    with col_status:
        if latest == "like":
            st.caption(
                "You marked this report useful."
            )

        elif latest == "dislike":
            st.caption(
                "You marked this report not useful."
            )

        else:
            st.caption(
                "One click is enough — "
                "no long rating form."
            )

    # One free-text field only.
    # The LLM can decode the meaning later.
    with st.form(
        key=(
            "free_text_feedback::"
            f"{report_id}"
        ),
        clear_on_submit=False,
    ):
        feedback_text = st.text_area(
            "Anything you'd like to add?",
            placeholder=(
                "For example: what was useful, "
                "missing, unclear, too obvious, "
                "or too speculative?"
            ),
            height=110,
        )

        submitted = (
            st.form_submit_button(
                "Submit feedback"
            )
        )

    if submitted:
        text = clean_text(
            feedback_text
        )

        if not text:
            st.warning(
                "Write a short comment "
                "before submitting."
            )

        else:
            event = (
                submit_feedback_event(
                    report=report,
                    actor_id=actor_id,
                    session_id_value=(
                        session_id_value
                    ),
                    feedback_service=(
                        feedback_service
                    ),
                    feedback_journal=(
                        feedback_journal
                    ),
                    telemetry=(
                        telemetry
                    ),
                    feedback_scope=(
                        "report"
                    ),
                    feedback_text=text,
                )
            )

            st.success(
                "Feedback saved."
            )

            feedback_types = list(
                event.get(
                    "feedback_types"
                )
                or []
            )

            if feedback_types:
                st.caption(
                    "Current interpretation: "
                    + ", ".join(
                        value.replace(
                            "_",
                            " ",
                        )
                        for value
                        in feedback_types
                    )
                )


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def main() -> None:
    st.set_page_config(
        page_title=(
            "AI Event Intelligence"
        ),
        page_icon="🔎",
        layout="wide",
    )

    report_service = (
        get_report_service()
    )

    telemetry = (
        get_telemetry_service()
    )

    feedback_service = (
        get_feedback_service()
    )

    feedback_journal = (
        get_feedback_journal()
    )

    actor_id = (
        get_or_create_local_actor_id()
    )

    session_id_value = (
        session_id()
    )

    st.title(
        "AI Event Intelligence"
    )

    st.caption(
        "Evidence-grounded research that connects events, "
        "surfaces underlying dynamics, and keeps major "
        "conclusions traceable to evidence."
    )

    # Load the current released-report catalogue, but never let an empty
    # catalogue remove the user's ability to start new research.
    try:
        reports = list(
            report_service.list_reports(
                state="released"
            )
            or []
        )
        report_load_error = ""

    except ReportServiceError as exc:
        reports = []
        report_load_error = clean_text(
            exc
        )

    st.subheader(
        "Research a new topic"
    )

    st.caption(
        "Run one topic, inspect the released report, then enter another topic "
        "here at any time. Existing reports remain available separately."
    )

    with st.form(
        key="new_research_form",
        clear_on_submit=False,
    ):
        new_research_question = st.text_area(
            "What do you want to research?",
            placeholder=(
                "For example: How will AI data-centre expansion affect "
                "power markets, semiconductors, and regulation in India?"
            ),
            # v13.1: what makes a topic yield insights (simulated runs, 18-19 Nov 2026).
            help=("Works best: a field with several active companies, governments or regulators, "
                  "in a few words (e.g. 'AI governance and regulation', 'semiconductor export "
                  "controls', 'EV battery supply chain'). A broad topic ('artificial intelligence') also "
                  "works: the run ranks its stories by insight potential and reads the strongest "
                  "few, though it collects more unrelated news first. Too narrow (one company's "
                  "single issue) leaves too few events to compare. Use the organisation "
                  "profile for whose point of view the insights take."),
            height=110,
        )

        research_depth = st.selectbox(
            "Research depth",
            options=[
                "fast",
                "deep",
            ],
            key="research_depth_selector",
            format_func=(
                lambda value: (
                    "Fast"
                    if value == "fast"
                    else "Deep"
                )
            ),
            help=(
                "Fast and Deep should use the same epistemic pipeline; "
                "the compiled execution profile controls the budget/depth."
            ),
        )

        focus_org = st.text_input(  # v6.30: whose side the advice takes (Klue/Feedly practice)
            "Organisation to advise (optional)",
            placeholder="e.g. OpenAI, Services Australia, HDFC Bank - leave empty to let the app pick",
            help=("The 'what to do next' section advises this organisation in depth, after targeted research on it. "
                  "Empty: the app picks the organisation the news affects most."),
        )

        run_research = (
            st.form_submit_button(
                "Run Research",
                type="primary",
            )
        )

    if run_research:
        os.environ["EVENT_INTELLIGENCE_FOCUS_ORG"] = clean_text(focus_org)
        question = clean_text(
            new_research_question
        )

        if not question:
            st.warning(
                "Enter a topic or research question first."
            )
        else:
            before_ids = {
                clean_text(
                    item.get(
                        "report_id"
                    )
                )
                for item in reports
                if isinstance(
                    item,
                    Mapping,
                )
                and clean_text(
                    item.get(
                        "report_id"
                    )
                )
            }

            st.caption(
                "Submitted research depth: "
                + (
                    "Deep"
                    if clean_text(research_depth).casefold() == "deep"
                    else "Fast"
                )
            )

            run_token = mark_research_run_started(question, clean_text(research_depth))
            try:
                with st.spinner(
                    "Running the evidence-grounded research pipeline..."
                ):
                    run_outcome = "failed"
                    try:
                        run_result = (
                            _run_research_via_existing_orchestrator(
                                research_question=question,
                                research_depth=(
                                    research_depth
                                ),
                            )
                        )
                        run_outcome = "finished"
                    except Exception as run_error:
                        run_outcome = f"failed: {type(run_error).__name__}: {clean_text(run_error)[:300]}"
                        raise
                    finally:
                        # Cleared even if this page has gone away, so any
                        # other open page sees the run end.
                        mark_research_run_finished(run_token, run_outcome)

            except ResearchRunnerUnavailableError as exc:
                st.error(
                    clean_text(
                        exc
                    )
                )

            except Exception as exc:
                st.error(
                    "Research run failed: "
                    + type(
                        exc
                    ).__name__
                    + ": "
                    + clean_text(
                        exc
                    )
                )

            else:
                try:
                    refreshed_reports = list(
                        report_service.list_reports(
                            state="released"
                        )
                        or []
                    )
                except ReportServiceError as exc:
                    st.error(
                        "Research finished, but released reports "
                        "could not be reloaded: "
                        + clean_text(
                            exc
                        )
                    )
                else:
                    refreshed_by_id = {
                        clean_text(
                            item.get(
                                "report_id"
                            )
                        ): item
                        for item in refreshed_reports
                        if isinstance(
                            item,
                            Mapping,
                        )
                        and clean_text(
                            item.get(
                                "report_id"
                            )
                        )
                    }

                    run_mapping = (
                        dict(run_result)
                        if isinstance(run_result, Mapping)
                        else {}
                    )
                    terminal = (
                        run_mapping.get("terminal_outcome")
                        if isinstance(
                            run_mapping.get("terminal_outcome"),
                            Mapping,
                        )
                        else {}
                    )

                    terminal_status = clean_text(
                        terminal.get("status")
                    ).casefold()
                    terminal_report_id = clean_text(
                        terminal.get("report_id")
                    )
                    result_report_id = (
                        terminal_report_id
                        or _extract_report_id_from_run_result(
                            run_result
                        )
                    )
                    run_id = clean_text(
                        run_mapping.get("run_id")
                    )
                    run_status = clean_text(
                        run_mapping.get("status")
                    )
                    terminal_stage = clean_text(
                        terminal.get("terminal_stage")
                    )
                    terminal_reason = clean_text(
                        terminal.get("reason")
                    )
                    terminal_reason_code = clean_text(
                        terminal.get("reason_code")
                    )
                    terminal_report_released = bool(
                        terminal.get("report_released")
                    )

                    # V4.10 contract: the orchestrator's terminal_outcome is the
                    # authoritative result of THIS run. Do not infer success from
                    # historical/new catalogue differences.
                    if terminal_status in {"released", "abstained"}:
                        if not result_report_id:
                            st.session_state[
                                "latest_run_release_status"
                            ] = {
                                "released": False,
                                "outcome": "contract_error",
                                "run_id": run_id,
                                "report_id": "",
                                "status": run_status,
                                "terminal_stage": terminal_stage,
                                "reason_code": "terminal_report_id_missing",
                                "reason": (
                                    terminal_reason
                                    or "The orchestrator reported a report-bearing "
                                    "terminal outcome without a report_id."
                                ),
                            }
                            st.error(
                                "Research reached a report-bearing terminal outcome "
                                "but returned no report ID. "
                                + (
                                    f"Run: `{run_id}`. "
                                    if run_id
                                    else ""
                                )
                                + (
                                    f"Stage: `{terminal_stage}`. "
                                    if terminal_stage
                                    else ""
                                )
                                + (terminal_reason or "")
                            )

                        elif result_report_id not in refreshed_by_id:
                            st.session_state[
                                "latest_run_release_status"
                            ] = {
                                "released": False,
                                "outcome": "persistence_mismatch",
                                "run_id": run_id,
                                "report_id": result_report_id,
                                "status": run_status,
                                "terminal_stage": terminal_stage,
                                "reason_code": "released_report_not_in_catalogue",
                                "reason": (
                                    terminal_reason
                                    or "The orchestrator returned a released report ID "
                                    "that ReportService could not reload."
                                ),
                            }
                            st.error(
                                "Research completed but the returned report could not "
                                "be loaded from the released-report catalogue. "
                                f"Report: `{result_report_id}`. "
                                + (
                                    f"Run: `{run_id}`. "
                                    if run_id
                                    else ""
                                )
                            )

                        else:
                            st.session_state[
                                "selected_report_id"
                            ] = result_report_id
                            st.session_state[
                                "latest_run_release_status"
                            ] = {
                                "released": True,
                                "outcome": terminal_status,
                                "run_id": run_id,
                                "report_id": result_report_id,
                                "status": run_status,
                                "terminal_stage": terminal_stage,
                                "reason_code": terminal_reason_code,
                                "reason": terminal_reason,
                                "report_released": terminal_report_released,
                            }
                            # No st.rerun(): refreshed_reports already contains the
                            # authoritative report and the renderer below can display it
                            # in this same Streamlit execution.

                    elif terminal_status == "failed":
                        st.session_state[
                            "latest_run_release_status"
                        ] = {
                            "released": False,
                            "outcome": "failed",
                            "run_id": run_id,
                            "report_id": result_report_id,
                            "status": run_status,
                            "terminal_stage": terminal_stage,
                            "reason_code": terminal_reason_code,
                            "reason": terminal_reason,
                            "report_released": terminal_report_released,
                        }
                        detail_parts = []
                        if run_id:
                            detail_parts.append(f"Run: `{run_id}`")
                        if terminal_stage:
                            detail_parts.append(f"Stage: `{terminal_stage}`")
                        if terminal_reason_code:
                            detail_parts.append(
                                f"Code: `{terminal_reason_code}`"
                            )
                        detail = (
                            " · ".join(detail_parts)
                            if detail_parts
                            else ""
                        )
                        st.error(
                            "Research run failed before a report was released."
                            + (" " + detail + "." if detail else "")
                            + (
                                " " + terminal_reason
                                if terminal_reason
                                else ""
                            )
                        )

                    else:
                        st.session_state[
                            "latest_run_release_status"
                        ] = {
                            "released": False,
                            "outcome": "contract_error",
                            "run_id": run_id,
                            "report_id": result_report_id,
                            "status": run_status,
                            "terminal_stage": terminal_stage,
                            "reason_code": "terminal_outcome_missing_or_invalid",
                            "reason": terminal_reason,
                        }
                        st.error(
                            "Research returned without a valid terminal_outcome. "
                            "Expected `released`, `abstained`, or `failed`."
                            + (
                                f" Run: `{run_id}`."
                                if run_id
                                else ""
                            )
                        )

    if report_load_error:
        st.error(
            "Could not load released reports: "
            + report_load_error
        )

    # Re-read after the research form so external/new runs are reflected on rerun.
    if not report_load_error:
        try:
            reports = list(
                report_service.list_reports(
                    state="released"
                )
                or []
            )
        except ReportServiceError as exc:
            reports = []
            report_load_error = clean_text(
                exc
            )
            st.error(
                "Could not refresh released reports: "
                + report_load_error
            )

    report_by_id = {
        clean_text(
            report.get(
                "report_id"
            )
        ): report
        for report in reports
        if isinstance(
            report,
            Mapping,
        )
        and clean_text(
            report.get(
                "report_id"
            )
        )
    }

    latest_run_release_status = st.session_state.get(
        "latest_run_release_status",
        {},
    )
    if (
        isinstance(latest_run_release_status, Mapping)
        and latest_run_release_status
    ):
        latest_run_id = clean_text(
            latest_run_release_status.get("run_id")
        )
        latest_report_id = clean_text(
            latest_run_release_status.get("report_id")
        )

        latest_outcome = clean_text(
            latest_run_release_status.get("outcome")
        ).casefold()
        latest_reason = clean_text(
            latest_run_release_status.get("reason")
        )
        latest_stage = clean_text(
            latest_run_release_status.get("terminal_stage")
        )

        if bool(
            latest_run_release_status.get("released")
        ):
            detail_parts = []
            if latest_report_id:
                detail_parts.append(
                    f"Report: `{latest_report_id}`"
                )
            if latest_run_id:
                detail_parts.append(
                    f"Run: `{latest_run_id}`"
                )

            details = (
                " " + " · ".join(detail_parts) + "."
                if detail_parts
                else ""
            )

            if latest_outcome == "abstained":
                st.info(
                    "Report completed. No hidden cross-actor insight passed its checks this run; "
                    "the briefing, implications and landscape are in the report."
                    + details
                    + " The selected report is loaded below."
                    + (
                        " " + latest_reason
                        if latest_reason
                        else ""
                    )
                )
            else:
                st.success(
                    "Latest research run completed and released a new report."
                    + details
                    + " The selected report is loaded below."
                )
        elif latest_outcome == "failed":
            detail_parts = []
            if latest_run_id:
                detail_parts.append(
                    f"Run: `{latest_run_id}`"
                )
            if latest_stage:
                detail_parts.append(
                    f"Stage: `{latest_stage}`"
                )
            st.error(
                "Latest research run failed before a report was released."
                + (
                    " " + " · ".join(detail_parts) + "."
                    if detail_parts
                    else ""
                )
                + (
                    " " + latest_reason
                    if latest_reason
                    else ""
                )
            )
        else:
            suffix = (
                f" Latest run: `{latest_run_id}`."
                if latest_run_id
                else ""
            )
            st.warning(
                "Latest-run status: no new report was released. "
                "Any report selectable below predates that run."
                + suffix
                + (
                    " " + latest_reason
                    if latest_reason
                    else ""
                )
            )

    # A run started from another page session (or before this page
    # reconnected) is still going: say so and check every 10 s; when it ends,
    # redraw so the newest report is selected below.
    running = research_run_in_progress()
    if running:
        started_label = report_generated_label({"created_at": running.get("started_at")})
        st.info(
            f"A research run started at {started_label} "
            f"({clean_text(running.get('depth')) or 'run'}: "
            f"'{clean_text(running.get('question'))[:80]}') is still running. "
            "Its report will appear here automatically when it finishes."
        )
        if hasattr(st, "fragment"):
            @st.fragment(run_every="10s")
            def wait_for_research_run() -> None:
                if research_run_in_progress() is None:
                    st.rerun()

            wait_for_research_run()
    else:
        last = research_run_last_outcome()
        if last and str(last.get("outcome", "")).startswith("failed"):
            if st.session_state.get("last_run_failure_shown") != last.get("finished_at"):
                st.session_state["last_run_failure_shown"] = last.get("finished_at")
                st.error(
                    "The last research run (ended "
                    + report_generated_label({"created_at": last.get("finished_at")})
                    + ") did not produce a report: "
                    + clean_text(last.get("outcome"))[:400]
                )

    # Newest first, by when each report was generated.
    report_ids = sorted(
        report_by_id,
        key=lambda report_id: clean_text(
            report_by_id[report_id].get("created_at")
        ),
        reverse=True,
    )

    if not report_ids:
        st.info(
            "No released research reports are available yet. "
            "Enter a topic above to start a research run."
        )
        return

    # When a report newer than any this session has seen appears (a run just
    # finished, or the app was reopened), show it. Otherwise a selection kept
    # from earlier would keep an old report on screen after a new run.
    newest_report_id = report_ids[0]
    if st.session_state.get("newest_report_id_seen") != newest_report_id:
        st.session_state["newest_report_id_seen"] = newest_report_id
        st.session_state["selected_report_id"] = newest_report_id

    if (
        st.session_state.get(
            "selected_report_id"
        )
        not in report_by_id
    ):
        st.session_state[
            "selected_report_id"
        ] = report_ids[0]

    selected_report_id = (
        st.sidebar.selectbox(
            "Research report",
            options=report_ids,
            key="selected_report_id",
            format_func=(
                lambda report_id: (
                    report_generated_label(report_by_id[report_id])
                    + " · "
                    + (
                        clean_text(
                            report_by_id[
                                report_id
                            ].get(
                                "research_question"
                            )
                        )
                        or report_id
                    )
                    + (" (newest)" if report_id == newest_report_id else "")
                )
            ),
        )
    )

    report = report_by_id.get(
        selected_report_id
    )

    if report is None:
        selected_report_id = (
            report_ids[0]
        )
        report = report_by_id[
            selected_report_id
        ]

    sections = report_sections(
        report
    )

    # Always say which report is on screen and when it was generated.
    st.caption(
        f"Showing report `{selected_report_id}` · generated "
        f"{report_generated_label(report)}"
    )
    if selected_report_id != newest_report_id:
        st.warning(
            "This is an older report (generated "
            f"{report_generated_label(report)}). The newest report was generated "
            f"{report_generated_label(report_by_id[newest_report_id])}; pick it in "
            "the sidebar under 'Research report'."
        )

    # Actual report-view interaction.
    record_ui_event(
        telemetry,
        event_type="report_viewed",
        report=report,
        actor_id=actor_id,
        session_id_value=(
            session_id_value
        ),
        dimensions={
            "topic_id": clean_text(
                report_value(
                    report,
                    "topic_id",
                )
            ),
            "research_question_present": bool(
                clean_text(
                    report.get(
                        "research_question"
                    )
                )
            ),
        },
        once_per_session=True,
    )

    st.sidebar.caption(
        f"Report: `{selected_report_id}`"
    )

    st.sidebar.caption(
        "Revision: `"
        + (
            clean_text(
                report.get(
                    "report_revision_id"
                )
            )
            or "unknown"
        )
        + "`"
    )

    research_question = (
        clean_text(
            report.get(
                "research_question"
            )
        )
    )

    st.subheader(
        research_question
        or "Research Report"
    )

    report_outcome = enum_text(
        report_value(
            report,
            "outcome",
            "",
        )
        or (
            report_value(
                report,
                "analysis_metadata",
                {},
            ).get(
                "outcome"
            )
            if isinstance(
                report_value(
                    report,
                    "analysis_metadata",
                    {},
                ),
                Mapping,
            )
            else ""
        )
    )
    if not report_outcome:
        # Stored report revisions keep the outcome inside their sections.
        section_metadata = sections.get("analysis_metadata")
        report_outcome = enum_text(
            sections.get("research_outcome")
            or (
                section_metadata.get("outcome")
                if isinstance(section_metadata, Mapping)
                else ""
            )
        )

    if report_outcome == "abstained":
        abstention_summary = clean_text(
            report_value(
                report,
                "abstention_summary",
                "",
            )
            or sections.get("abstention_summary")
        )
        abstention = report_value(
            report,
            "abstention",
            {},
        ) or sections.get("abstention")
        if not isinstance(
            abstention,
            Mapping,
        ):
            abstention = {}

        classification = clean_text(
            report_value(
                report,
                "abstention_classification",
                "",
            )
            or sections.get("abstention_classification")
            or abstention.get(
                "classification"
            )
        )
        abstention_stage = clean_text(
            abstention.get(
                "stage"
            )
        )
        rejection_reasons = [
            clean_text(
                value
            )
            for value in as_list(
                abstention.get(
                    "final_rejection_reasons"
                )
            )
            if clean_text(
                value
            )
        ]

        st.info(
            abstention_summary
            or (
                "No hidden cross-actor insight passed its evidence checks in this run. "
                "The rest of the report is complete."
            )
        )

        abstention_details = []
        if classification:
            abstention_details.append(
                "classification="
                + classification
            )
        if abstention_stage:
            abstention_details.append(
                "stage="
                + abstention_stage
            )
        if abstention_details:
            st.caption(
                "Hidden-insight check: "
                + " | ".join(
                    abstention_details
                )
            )

        if rejection_reasons:
            with st.expander(
                "Why no hidden insight was released",
                expanded=False,
            ):
                for reason in rejection_reasons:
                    st.markdown(
                        "- "
                        + reason
                    )

        for line in explanatory_fallback_lines(report):
            st.markdown(line)

        render_idea_list(report)
        render_claim_support_check(report)
        render_run_metrics(report)

    # -----------------------------------------------------------------------
    # Optional executive synthesis
    # -----------------------------------------------------------------------

    executive = (
        sections.get(
            "executive_synthesis"
        )
        or report_value(
            report,
            "executive_synthesis",
            {},
        )
    )

    if executive:
        st.header(
            "Executive Synthesis"
        )

        if isinstance(
            executive,
            Mapping,
        ):
            what = clean_text(
                executive.get(
                    "what_is_happening"
                )
                or executive.get(
                    "summary"
                )
                or executive.get(
                    "text"
                )
            )

            meaning = clean_text(
                executive.get(
                    "what_it_may_mean"
                )
                or executive.get(
                    "interpretation"
                )
            )

            uncertainty = (
                clean_text(
                    executive.get(
                        "main_uncertainty"
                    )
                )
            )

            (
                col_a,
                col_b,
            ) = st.columns(
                2
            )

            with col_a:
                st.subheader(
                    "What is happening"
                )

                st.write(
                    what
                    or (
                        "No executive synthesis "
                        "available."
                    )
                )

            with col_b:
                st.subheader(
                    "What it may mean"
                )

                st.write(
                    meaning
                    or (
                        "No interpretation "
                        "available."
                    )
                )

            if uncertainty:
                st.info(
                    "Main uncertainty: "
                    + uncertainty
                )

            render_evidence_refs(
                evidence_ids(
                    executive
                )
            )

        else:
            st.write(
                executive
            )

    render_main_finding(report, sections, report_outcome)

    # -----------------------------------------------------------------------
    # Canonical report sections
    # -----------------------------------------------------------------------

    (
        tab_landscape,
        tab_connections,
        tab_underneath,
        tab_insights,
        tab_effects,
        tab_counter,
        tab_watch,
        tab_evidence,
    ) = st.tabs(
        [
            "Event Landscape",
            "Connections",
            "What Is Happening Underneath",
            "Hidden Insights",
            "Second-Order Effects",
            "Counterevidence",
            "What to Watch",
            "Evidence Trail",
        ]
    )

    with tab_landscape:
        st.header(
            "Event Landscape"
        )

        st.caption(
            "The developments that matter "
            "to the research question."
        )

        material_events, other_events = split_material_landscape(
            sections
        )

        render_item_list(
            material_events,
            empty_message=(
                "No material events "
                "were included."
            ),
        )

        if other_events:
            with st.expander(
                f"Other events considered ({len(other_events)}) - "
                "not used by the findings above",
                expanded=False,
            ):
                render_item_list(
                    other_events,
                    empty_message="",
                )

    with tab_connections:
        st.header(
            "Connections"
        )

        st.caption(
            "How developments relate to one another "
            "rather than appearing as isolated headlines."
        )

        render_item_list(
            sections.get(
                "connections"
            ),
            empty_message=(
                "No material connections "
                "were established."
            ),
        )

    with tab_underneath:
        st.header(
            "What Is Happening Underneath"
        )

        render_item_list(
            sections.get(
                "what_is_happening_underneath"
            ),
            empty_message=(
                "No material underlying "
                "mechanism was established."
            ),
        )

    with tab_insights:
        st.header(
            "Hidden / Easy-to-Miss Insights"
        )

        st.caption(
            "Cross-event inferences and structural implications. "
            "Each insight can be rated with a simple Like or Dislike."
        )

        render_hidden_insights(
            report=report,
            items=sections.get(
                "hidden_insights"
            ),
            actor_id=actor_id,
            session_id_value=(
                session_id_value
            ),
            feedback_service=(
                feedback_service
            ),
            feedback_journal=(
                feedback_journal
            ),
            telemetry=telemetry,
        )

        if report_outcome != "abstained":
            render_idea_list(report)
            render_claim_support_check(report)
            render_run_metrics(report)

    with tab_effects:
        st.header(
            "Second-Order Effects"
        )

        render_item_list(
            sections.get(
                "second_order_effects"
            ),
            empty_message=(
                "No material second-order "
                "effect was identified."
            ),
        )

    with tab_counter:
        st.header(
            "Counterevidence & "
            "Alternative Explanations"
        )

        st.caption(
            "Evidence or interpretations that could "
            "weaken the main synthesis."
        )

        render_item_list(
            sections.get(
                "counterevidence_and_alternative_explanations"
            ),
            empty_message=(
                "No material counterevidence "
                "or alternative explanation "
                "was identified."
            ),
        )

    with tab_watch:
        st.header(
            "What to Watch"
        )

        render_item_list(
            sections.get(
                "what_to_watch"
            ),
            empty_message=(
                "No watch signals were included."
            ),
        )

        st.divider()

        st.subheader(
            "Critical Unknowns"
        )

        render_item_list(
            sections.get(
                "critical_unknowns"
            ),
            empty_message=(
                "No critical unknowns "
                "were listed."
            ),
        )

    with tab_evidence:
        st.header(
            "Evidence Trail"
        )

        st.caption(
            "Trace report conclusions back to the evidence "
            "records used during reasoning."
        )

        render_evidence_trail(
            sections.get(
                "evidence_trail"
            ),
            report=report,
            actor_id=actor_id,
            session_id_value=(
                session_id_value
            ),
            telemetry=telemetry,
        )

    # -----------------------------------------------------------------------
    # Optional downstream decision support
    # -----------------------------------------------------------------------

    render_decision_agent_panel(
        report=report,
    )

    # -----------------------------------------------------------------------
    # Report-level feedback
    # -----------------------------------------------------------------------

    render_report_feedback(
        report=report,
        actor_id=actor_id,
        session_id_value=(
            session_id_value
        ),
        feedback_service=(
            feedback_service
        ),
        feedback_journal=(
            feedback_journal
        ),
        telemetry=telemetry,
    )

    # -----------------------------------------------------------------------
    # Metadata
    # -----------------------------------------------------------------------

    metadata = report_value(
        report,
        "metadata",
        {},
    )

    if (
        isinstance(
            metadata,
            Mapping,
        )
        and metadata
    ):
        with st.sidebar.expander(
            "Run metadata"
        ):
            st.json(
                dict(
                    metadata
                )
            )

    with st.sidebar.expander(
        "Measurement"
    ):
        st.caption(
            "Measured automatically: report views, "
            "insight impressions, report ratings, "
            "insight ratings, feedback submissions, "
            "and evidence-trail engagement."
        )

        st.caption(
            "Raw written feedback is stored locally "
            "in the feedback journal and is not copied "
            "into telemetry."
        )

        st.caption(
            f"Dashboard: `{DASHBOARD_VERSION}`"
        )


if __name__ == "__main__":
    main()