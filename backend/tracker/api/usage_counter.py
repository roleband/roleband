"""Counts each successful mutation by its stable action name (docs/architecture.md).

A raw ASGI middleware, mounted inside `LoopbackBoundary` (so a refused request
is never counted) and around the router. After the response it reads the route
the router matched (`scope["route"].path`, the TEMPLATE, `/api/jobs/{job_id}/
favorite`, never the requested path with its ids) and the status it answered,
and a 2xx adds one to that route's action in the in-process tally
(`usage_stats.tally`). Nothing is written in the request: the tally is drained
to the outbox every minute, and only while the user shares usage.

An unhandled exception in any request, a read included, is scrubbed into the
tally (only while crash reports are shared) and re-raised untouched, so the
response is the 500 it always was. Only unsafe methods are counted as actions.

Every unsafe route is either in `ACTIONS` or in `NOT_COUNTED` with its reason;
`tests/test_usage_counter.py` fails a route that is in neither, so a new
endpoint is a decision, not a silent gap.
"""

from __future__ import annotations

from collections.abc import Mapping

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tracker.api.boundary import SAFE_METHODS
from tracker.usage_stats.scrub import scrub
from tracker.usage_stats.tally import TALLY, ApiTally

#: (method, route template) -> the action `daily_action` reports.
ACTIONS: Mapping[tuple[str, str], str] = {
    ("DELETE", "/api/company-profiles/{slug}/manual/{field}"): "company_profile_field_cleared",
    ("DELETE", "/api/intelligence/cloud-models/{profile_id}"): "cloud_model_removed",
    ("DELETE", "/api/intelligence/local-models/{profile_id}"): "local_model_removed",
    ("DELETE", "/api/jobs/{job_id}/favorite"): "unsave_job",
    ("DELETE", "/api/jobs/{job_id}/feedback"): "undismiss_job",
    ("DELETE", "/api/lineage/links/{link_id}"): "lineage_link_removed",
    ("DELETE", "/api/profile/pay-floor"): "pay_floor_cleared",
    ("DELETE", "/api/scope/rules/{rule_id}"): "scope_rule_removed",
    ("PATCH", "/api/companies/{slug}"): "company_updated",
    ("PATCH", "/api/company-profiles/{slug}"): "company_profile_edited",
    ("PATCH", "/api/schedule/{binding_id}"): "company_schedule_changed",
    ("POST", "/api/companies"): "add_company",
    ("POST", "/api/companies/{company}/recipe"): "recipe_started",
    ("POST", "/api/companies/{slug}/board/find"): "board_search",
    ("POST", "/api/connector-recipes"): "recipe_created",
    ("POST", "/api/connector-recipes/{slug}/activate"): "recipe_activated",
    ("POST", "/api/connector-recipes/{slug}/revisions/{revision_id}/validate"): "recipe_validated",
    ("POST", "/api/connectors/preview"): "connector_previewed",
    ("DELETE", "/api/plugins/{plugin_id}"): "plugin_uninstalled",
    ("POST", "/api/plugins/{plugin_id}/approve"): "plugin_approved",
    ("POST", "/api/plugins/{plugin_id}/disable"): "plugin_disabled",
    ("POST", "/api/plugins/{plugin_id}/enable"): "plugin_enabled",
    ("POST", "/api/plugins/{plugin_id}/pause"): "plugin_paused",
    ("POST", "/api/plugins/{plugin_id}/refresh"): "plugin_refreshed",
    ("POST", "/api/plugins/{plugin_id}/remove-data"): "plugin_data_removed",
    ("POST", "/api/plugins/{plugin_id}/resume"): "plugin_resumed",
    ("PUT", "/api/plugins/{plugin_id}/schedule"): "plugin_schedule_set",
    ("POST", "/api/intelligence/cloud-models"): "cloud_model_added",
    ("POST", "/api/intelligence/cloud-models/{profile_id}/test"): "cloud_model_tested",
    ("POST", "/api/intelligence/local-models"): "local_model_added",
    ("POST", "/api/intelligence/local-models/server"): "local_server_controlled",
    ("POST", "/api/intelligence/local-models/{profile_id}/test"): "local_model_tested",
    ("POST", "/api/intelligence/matching/resume"): "matching_resumed",
    ("POST", "/api/intelligence/matching/stop"): "matching_stopped",
    ("POST", "/api/intelligence/test"): "intelligence_tested",
    ("POST", "/api/jobs/{job_id}/place-set/review"): "place_set_reviewed",
    ("POST", "/api/jobs/{job_id}/posting-page"): "posting_page_opened",
    ("POST", "/api/jobs/{job_id}/view"): "job_opened",
    ("POST", "/api/lineage/links/{link_id}/analyze"): "lineage_link_analyzed",
    ("POST", "/api/lineage/links/{link_id}/review"): "lineage_link_reviewed",
    ("POST", "/api/notifications/read_all"): "notifications_read_all",
    ("POST", "/api/notifications/unread"): "notifications_marked_unread",
    ("POST", "/api/notifications/{notification_id}/dismiss"): "notification_dismissed",
    ("POST", "/api/notifications/{notification_id}/read"): "notification_read",
    ("POST", "/api/notifications/{notification_id}/restore"): "notification_restored",
    ("POST", "/api/notifications/{notification_id}/unread"): "notification_unread",
    ("POST", "/api/profile/suggestions/{suggestion_id}/accept"): "suggestion_accepted",
    ("POST", "/api/profile/suggestions/{suggestion_id}/dismiss"): "suggestion_dismissed",
    ("POST", "/api/scope/preview"): "scope_previewed",
    ("POST", "/api/scope/refresh"): "scope_refreshed",
    ("POST", "/api/scope/rules"): "scope_rule_added",
    ("POST", "/api/sync"): "sync_started",
    ("POST", "/api/sync/cancel"): "sync_cancelled",
    ("POST", "/api/twins/links"): "twin_link_added",
    ("POST", "/api/twins/links/{link_id}/analyze"): "twin_link_analyzed",
    ("POST", "/api/twins/links/{link_id}/review"): "twin_link_reviewed",
    ("PUT", "/api/companies/directory/follow"): "follow_all",
    ("PUT", "/api/companies/selection"): "company_selection_saved",
    ("PUT", "/api/companies/{slug}/board"): "company_board_set",
    ("PUT", "/api/compare-selection"): "compare_set",
    ("PUT", "/api/intelligence"): "apple_intelligence_set",
    ("PUT", "/api/intelligence/agents"): "agent_access_set",
    ("PUT", "/api/intelligence/cloud-models/{profile_id}"): "cloud_model_edited",
    ("PUT", "/api/intelligence/egress"): "ai_egress_set",
    ("PUT", "/api/intelligence/local-models/active/select"): "local_model_selected",
    ("PUT", "/api/intelligence/local-models/enabled"): "local_models_toggled",
    ("PUT", "/api/intelligence/local-models/{profile_id}"): "local_model_edited",
    ("PUT", "/api/intelligence/matching/tier"): "matching_tier_set",
    ("PUT", "/api/jobs/{job_id}/favorite"): "save_job",
    ("PUT", "/api/jobs/{job_id}/feedback"): "dismiss_job",
    ("PUT", "/api/jobs/{job_id}/pursuit"): "pursuit_stage_set",
    ("PUT", "/api/profile/pay-floor"): "pay_floor_set",
    ("PUT", "/api/schedule/plan"): "schedule_plan_set",
    ("PUT", "/api/settings"): "settings_saved",
    ("PUT", "/api/settings/intent"): "intent_saved",
    ("PUT", "/api/settings/locale"): "locale_set",
    ("PUT", "/api/settings/retention"): "retention_set",
    # The price key itself never leaves; only that one was saved or removed.
    ("PUT", "/api/settings/price-feed"): "price_key_saved",
    ("DELETE", "/api/settings/price-feed"): "price_key_removed",
}

#: Unsafe routes deliberately not counted, each with its reason.
NOT_COUNTED: Mapping[tuple[str, str], str] = {
    ("PATCH", "/api/intelligence/agents"): "individual sharing and action choices stay in Settings",
    ("PATCH", "/api/intelligence/agents/apps/{app}"): "one app's sharing and action choices stay in Settings",
    ("POST", "/api/intelligence/agents/apps/{app}/credential/allow"): "an app's credential stays in Settings",
    ("POST", "/api/intelligence/agents/apps/{app}/credential/revoke"): "an app's credential stays in Settings",
    ("POST", "/api/agent/credentials"): "an app registering its credential is the transport, not an action",
    ("POST", "/api/companies/{company}/recipe-rebind"): "source identity review is recorded in the local audit",
    ("POST", "/api/companies/{company}/recipe-rebind/{binding_id}/decisions"): "source identity decisions stay in the local audit",
    ("POST", "/api/companies/{company}/recipe-rebind/{binding_id}/rollback"): "source rollback is recorded in the local audit",
    ("POST", "/api/companies/{company}/recipe-rebind/{binding_id}/activate"): "reviewed source activation stays in the local audit",
    ("PUT", "/api/usage/consent"): "usage sharing's own control: the consent is recorded, not counted",
    ("PUT", "/api/settings/view-choices/{name}"): (
        "how the person arranges the screens: a display choice, and a new action would "
        "widen the catalogue and re-ask every sharer"),
    ("POST", "/api/jobs/{job_id}/description"): (
        "a read Job detail sends by itself for a posting with no text: the open is counted as "
        "job_opened, and a new action would widen the catalogue and re-ask every sharer"),
    ("PUT", "/api/plugins/{plugin_id}/robots"): (
        "a consent the user gives a plugin past its sites' robots rules: recorded on its install, "
        "not counted"),
    ("PUT", "/api/picks/mode"): "pausing the person's own top picks or changing its daily limit: a new action would re-ask every sharer",
    ("PATCH", "/api/picks/scope"): (
        "where the person's own top picks look, its dry runs included: a new action would re-ask every sharer"),
    ("POST", "/api/picks/opened"): "a visit mark that puts out the rail's dot: opening a screen is not an action",
    ("DELETE", "/api/picks/setup"): "the person taking back their CV and brief must not leave a trace",
    **{
        (method, path): "what the person told their assistants is theirs to change without a trace"
        for method, path in (
            ("PUT", "/api/told/{entry_id}"), ("PATCH", "/api/told/{entry_id}"), ("DELETE", "/api/told/{entry_id}"),
            ("DELETE", "/api/told"),
        )
    },
    ("POST", "/api/usage/install-id/reset"): "usage sharing's own control: a reset must not leave a trace",
    ("POST", "/api/agent/v1/recipes/validate"): (
        "an agent read that sends its recipe as a body: it changes nothing, and no agent read is counted"),
    ("POST", "/api/agent/v1/picks/runs/next"): "the agent's page handoffs are recorded in the local audit",
    **{
        (method, path): (
            "an agent's write: a new action would widen the catalogue and re-ask every sharer, and the "
            "write is recorded in the local audit and its receipt")
        for method, path in (
            ("PUT", "/api/agent/v1/pursuits/{opportunity_id}"),
            ("PATCH", "/api/agent/v1/pursuits/{opportunity_id}"),
            ("POST", "/api/agent/v1/pursuits/{opportunity_id}/documents/cv-draft"),
            ("PUT", "/api/agent/v1/pursuits/{opportunity_id}/cv-notes"),
            ("POST", "/api/agent/v1/told"),
            ("POST", "/api/agent/v1/told/forget"),
            ("POST", "/api/agent/v1/recipes/drafts"),
            ("POST", "/api/agent/v1/duplicates/verdicts"),
            ("POST", "/api/agent/v1/pursuits/{opportunity_id}/steps"),
            ("PATCH", "/api/agent/v1/pursuits/{opportunity_id}/steps/{step_id}"),
            ("POST", "/api/agent/v1/pursuits/{opportunity_id}/steps/{step_id}/done"),
            ("POST", "/api/agent/v1/pursuits/{opportunity_id}/steps/{step_id}/undo"),
            ("POST", "/api/agent/v1/pursuits/{opportunity_id}/proposals"),
            ("PUT", "/api/agent/v1/background"),
            ("POST", "/api/agent/v1/background/documents"),
            ("PATCH", "/api/agent/v1/brief"),
            ("PATCH", "/api/agent/v1/radar/filters"),
            ("POST", "/api/agent/v1/picks/runs"),
            ("POST", "/api/agent/v1/picks/verdicts"),
            ("POST", "/api/agent/v1/picks/runs/finish"),
            ("PUT", "/api/agent/v1/picks/mode"),
            ("POST", "/api/agent/v1/companies/{company}/follow"),
            ("POST", "/api/agent/v1/companies/{company}/unfollow"),
            ("PATCH", "/api/agent/v1/picks/scope"),
            ("POST", "/api/agent/v1/companies/follow-set"),
            ("PATCH", "/api/agent/v1/radar/setup/draft"),
            ("POST", "/api/agent/v1/radar/setup/start"),
        )
    },
    **{
        (method, path): (
            "an application's own comments, interviews and their proposals, next steps, CV and cover "
            "letter, and the Undo of a move: the stage "
            "change is the counted action, and a new action would widen the catalogue and re-ask "
            "every sharer")
        for method, path in (
            ("POST", "/api/jobs/{job_id}/pursuit/comments"),
            ("PUT", "/api/jobs/{job_id}/pursuit/comments/{comment_id}"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/comments/{comment_id}"),
            ("POST", "/api/jobs/{job_id}/pursuit/interviews"),
            ("PATCH", "/api/jobs/{job_id}/pursuit/interviews/{interview_id}"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/interviews/{interview_id}"),
            ("POST", "/api/jobs/{job_id}/pursuit/moves/{move_id}/undo"),
            ("POST", "/api/jobs/{job_id}/pursuit/proposals/{proposal_id}/accept"),
            ("POST", "/api/jobs/{job_id}/pursuit/proposals/{proposal_id}/dismiss"),
            ("POST", "/api/jobs/{job_id}/pursuit/steps"),
            ("PATCH", "/api/jobs/{job_id}/pursuit/steps/{step_id}"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/steps/{step_id}"),
            ("POST", "/api/jobs/{job_id}/pursuit/documents"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/documents/{document_id}"),
            ("PUT", "/api/jobs/{job_id}/pursuit/documents/{document_id}/choice"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/documents/{document_id}/choice"),
            ("POST", "/api/jobs/{job_id}/pursuit/submissions"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/submissions/{submission_id}"),
        )
    },
    **{
        ("POST", path): "the browser handoff signing the Radar in to its own engine: authentication, not an action"
        for path in ("/api/local-auth/browser-ticket", "/api/local-auth/browser-session")
    },
    **{
        (method, path): (
            "the person's own offer and private-company valuations stay on this computer: not even "
            "that one was saved is counted")
        for method, path in (
            ("PUT", "/api/profile/offer"),
            ("DELETE", "/api/profile/offer"),
            ("PUT", "/api/profile/offer/valuations/{company}"),
            ("DELETE", "/api/profile/offer/valuations/{company}"),
            ("PUT", "/api/jobs/{job_id}/pursuit/offer"),
            ("PATCH", "/api/jobs/{job_id}/pursuit/offer"),
            ("DELETE", "/api/jobs/{job_id}/pursuit/offer"),
            ("POST", "/api/jobs/{job_id}/pursuit/offer/attach"),
            ("PATCH", "/api/agent/v1/offers/{opportunity_id}/notes"),
        )
    },
    ("POST", "/api/settings/price-feed/refresh"): (
        "asks now for what the prices job does on its own; the key saved and removed are the counted "
        "choices, and a new action would widen the catalogue and re-ask every sharer"),
}


class UsageCounter:
    """ASGI middleware: tally successful mutations and unhandled crashes."""

    def __init__(self, app: ASGIApp, *, tally: ApiTally = TALLY) -> None:
        self.app = app
        self.tally = tally

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 0

        async def send_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_status)
        except Exception as exc:
            self.tally.crash(scrub(exc))
            raise
        if scope["method"] not in SAFE_METHODS and 200 <= status < 300:
            route = scope.get("route")
            template = getattr(route, "path", None)
            action = ACTIONS.get((scope["method"], template)) if template else None
            if action is not None:
                self.tally.count(action)
