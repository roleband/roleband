// Typed client for the tracker API (proxied to the FastAPI backend).
//
// Wire types for routes that declare a response model are DERIVED from
// `api.gen.ts`, which is generated from the server's OpenAPI schema — never
// restated here. Change the Pydantic model, regenerate (backend
// `scripts.export_openapi`, then `npm run gen:api`), and every consumer that
// disagrees stops compiling. `src/test/api-contract.types.ts` checks the
// client returns exactly what those operations declare. The hand-written interfaces left in
// the domain modules are client-side query and view types, or describe a
// route that still returns an unmodelled dict.
//
// The client is split by domain: each module under this directory
// holds its routes' wire types and methods, `transport.ts` the request
// boundary, and this file composes the one `api` object every screen calls.
// Importers write `../api`.

import { agentActivityApi } from "./agentActivity";
import { applicationsApi } from "./applications";
import { jobsApi } from "./jobs";
import { opsApi } from "./ops";
import { statisticsApi } from "./statistics";
import { skillsApi } from "./skills";
import { lineageApi } from "./lineage";
import { companiesApi } from "./companies";
import { notificationsApi } from "./notifications";
import { offersApi } from "./offers";
import { scopeApi } from "./scope";
import { intelligenceApi } from "./intelligence";
import { profileApi } from "./profile";
import { recipesApi } from "./recipes";
import { usageApi } from "./usage";
import { pluginsApi } from "./plugins";
import { picksApi } from "./picks";
import { toldApi } from "./told";
import { startupApi } from "./startup";

export const api = {
  ...startupApi,
  ...jobsApi,
  ...applicationsApi,
  ...opsApi,
  ...statisticsApi,
  ...skillsApi,
  ...lineageApi,
  ...companiesApi,
  ...notificationsApi,
  ...offersApi,
  ...scopeApi,
  ...intelligenceApi,
  ...profileApi,
  ...recipesApi,
  ...usageApi,
  ...pluginsApi,
  ...agentActivityApi,
  ...picksApi,
  ...toldApi,
};

export { ApiError, isNotFound } from "./transport";
export type {
  PassCode,
  PassedOver,
  PicksScopeChange,
  PicksScopeFilters,
  PicksScopeInput,
  PicksScopeRead,
  PicksScopeResult,
  PicksScopeView,
  PicksState,
} from "./picks";
export type { ToldEverything, ToldItem } from "./told";
export { DEFAULT_FILTERS } from "./jobs";
export { PRICE_FEED_KEY_URL } from "./companies";
export { CLI_GUIDE_URL } from "./intelligence";
export type {
  CompComponent, CompProvenance, CompSource, CompareScope, CompareSelection, DisclosedComp, DismissResult,
  Facets, Filters, ImportanceBand, Job, JobCompPackage, JobCompPolicy, JobCompReconciliation,
  JobDescriptionSection, JobDetail, JobDetailRow, JobList, JobQualification, JobRequirements,
  JobSkill, JobSkillEvidence, JobSort, JobViewResult, LifecycleEvent, ListingEvent, ListingHistory, ParsedQuery,
  PostingTextResult, RelevanceReview, RequirementModality, SimilarJob, SimilarJobs, SortOrder,
} from "./jobs";
export type {
  ScheduleBinding, SchedulePlan, SchedulePlanUpdate, ScheduleProvider, ScheduleTimeUpdate, ScheduleUpcomingRun,
  ScheduleWindow, SourceOutcome, SyncCancelResult, SyncResult,
  SyncSchedule, SyncTarget, SyncTargets, SystemStatus,
} from "./ops";
export type {
  CompPackage,
  CompPartSource, CompTrajectory, CompTrajectoryChoice, OfferTerms, OfferTermsCompany, CompTrajectoryCompany, CompTrajectorySetApart,
  CompensationStats, Demand, InsightsHistory, InsightsScope, DisclosedBand, LevelGuide, LevelGuideCell, LevelGuideCompany, LevelGuideEntry, PostedCountry, PostedLevel, PostedPay, HiringCompany, HiringRegion,
  DisclosureGroup, DisclosureLevel, DisclosureRates, OverviewKpis,
  OverviewSkill, PayDiscipline, PayTable, PayTableEquity, PayTableRange, PayTableReason, PayTableRow, PayTableSkill,
  StatisticsOverview, Stats, VelocityAging, VelocityCompany,
  VelocityKpis, VelocityStats,
} from "./statistics";
export type {
  SkillsQuery, TopSkill, TopSkills,
} from "./skills";
export type {
  DecidedQuery, DecidedReviewItem, DescriptionDiffEvidence, DuplicateLLMAssessment, DuplicateProposal,
  DuplicateReviewItem, DuplicateReviewList, DuplicateReviewSummaryList, DuplicateVerdictResult,
  LineageDetail, LineageDiff, LineageLink,
  LineageMember, LineageReviewItem, LineageVerdict, PlaceSetDecision,
  PlaceSetDetail, PlaceSetMember, TwinDetail, TwinMember,
  TwinProposal, TwinReviewItem, TwinReviewList, TwinReviewSummaryList, TwinVerdict, TwinVerdictResult,
} from "./lineage";
export type {
  AddCompanyPayload, BoardSearch, CompanyBenefitGroup, CompanyBenefitItem, CompanyCard,
  AgreementPayload, CompanyCompLevel, CompanyConnectorState, CompanyConsent, CompanyDirectoryMatch, CompanyDirectorySearch, CompanyDirectoryStatus,
  CompanyDiscoveryCompany, CompanyDiscoverySector,
  CompanyDiscoveryState, CompanyList, CompanyLocation, CompanyNames, CompanyOpenCounts, CompanyPrices,
  CompanyProfileDetail, CompanyProfileFieldWrite, CompanyProfileList, CompanyProfileSummary,
  DataHealth, FieldCandidate, FieldConflict, Freshness, PriceBar, PriceFeedState, ProfileField, ReviewItem,
  MovedBoard, ReviewReason, TrackedCompany,
} from "./companies";
export type { Notification, NotificationList, NotificationParams } from "./notifications";
export type {
  DecoderCell, FirstSetupState, LocaleSettings, ProfileState, RetentionChoice, RetentionState, RetentionUpdate, ViewChoices,
  PlaceResult, PlaceSearch, ScopeAxes, ScopeCatalog, ScopeCatalogCompany, ScopePreview, ScopeCategory, ScopeCells,
  ScopeDomain, ScopeLevel, ScopeLocation, ScopeRefreshResult, ScopeRoleGroup, ScopeRule, UnionResult,
  ScopeRulePayload, ScopeSettingsPayload, ScopeSettingsSaveResult, ScopeTrack,
  StoredPersonaProfile,
} from "./scope";
export type {
  AgentAccessChoices, AgentAccessInput, AgentAccessState, AppAccessChoices, CloudLLMProfile, CloudLLMProfileInput, CloudLLMState, CloudLLMTestResult,
  IntelligenceAvailability, IntelligenceExtracted, IntelligenceFit, IntelligenceFitBand,
  IntentStatementResult,
  IntelligenceFitBandPreview, IntelligenceRouting, IntelligenceStatus, IntelligenceTestResult,
  IntelligenceTier, LocalLLMMetrics, LocalLLMParameters, LocalLLMProfile, LocalLLMProfileInput,
  LocalLLMState, LocalLLMTestResult, LocalServerControlResult, LocalServerStatus, MatchingStatus,
  MatchingStopResult, MatchingTier, MatchingTierOption, ProviderOrigin,
} from "./intelligence";
export type {
  ActivityItem,
  NotesVersion,
  ApplicationBoard,
  ApplicationCalendarItem,
  ApplicationCard,
  ApplicationCardInterview,
  ApplicationDetail,
  ApplicationDocument,
  ApplicationCvNotes,
  ApplicationDocuments,
  ApplicationSubmission,
  DocumentKind,
  ApplicationFunnel,
  ApplicationInterview,
  ApplicationProposal,
  ApplicationStep,
  ApplicationWeek,
  FunnelStage,
  WeekDue,
  InterviewUpdate,
  InterviewWrite,
  StepUpdate,
  StepWrite,
} from "./applications";
export type { KeptOffer, OfferComparison, OfferMeasure, OfferUpdate, OfferWrite } from "./offers";
export type {
  OfferAnswers, OfferDraft, OfferStep, ValuationDraft,
  PayFloor, ProfileSuggestion, ProfileSuggestionBasis, PursuitInfo, PursuitListItem, PursuitStage,
} from "./profile";
export type {
  RecipeBinding, RecipeCheck, RecipeDetail, RecipeList, RecipePreviewJob, RecipeRevision,
  RecipeSummary, SavedRecipeVersion,
} from "./recipes";
export type {
  UsageConsent, UsageGroup, UsageGroupState, UsagePreview, UsageSent, UsageState, UsageStatus,
} from "./usage";
export type {
  CapabilityView, PluginActionResult, PluginApproval, PluginDetail, PluginRefreshResult, PluginRemoveDataResult,
  PluginRobots, PluginRobotsSite, PluginRunOutcome, PluginRunView, PluginSchedule, PluginSlot, PluginView,
  PluginsResponse, ReferenceView,
} from "./plugins";
