from __future__ import annotations

from enum import Enum
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


# ============================================================
# ENUMS
# ============================================================

class ParentSex(str, Enum):
    MALE = "male"
    FEMALE = "female"
    UNKNOWN = "unknown"


class Zygosity(str, Enum):
    HOMOZYGOUS = "homozygous"
    HETEROZYGOUS = "heterozygous"
    HEMIZYGOUS = "hemizygous"
    UNKNOWN = "unknown"


class VariantClassification(str, Enum):
    PATHOGENIC = "pathogenic"
    LIKELY_PATHOGENIC = "likely_pathogenic"
    VUS = "vus"
    LIKELY_BENIGN = "likely_benign"
    BENIGN = "benign"
    UNKNOWN = "unknown"


class ConsanguinityType(str, Enum):
    UNRELATED = "unrelated"
    FIRST_COUSIN = "first_cousin"
    SECOND_COUSIN = "second_cousin"
    THIRD_COUSIN = "third_cousin"
    FIRST_COUSIN_ONCE_REMOVED = "first_cousin_once_removed"
    SECOND_COUSIN_ONCE_REMOVED = "second_cousin_once_removed"
    DOUBLE_FIRST_COUSIN = "double_first_cousin"
    HALF_SIBLING = "half_sibling"
    UNCLE_NIECE = "uncle_niece"
    OTHER = "other"
    UNKNOWN = "unknown"


class HealthStatus(str, Enum):
    AFFECTED = "affected"
    UNAFFECTED = "unaffected"
    UNKNOWN = "unknown"


class FamilyRelationship(str, Enum):
    MOTHER = "mother"
    FATHER = "father"
    SIBLING = "sibling"
    HALF_SIBLING = "half_sibling"
    CHILD = "child"
    MATERNAL_GRANDPARENT = "maternal_grandparent"
    PATERNAL_GRANDPARENT = "paternal_grandparent"
    MATERNAL_AUNT_UNCLE = "maternal_aunt_uncle"
    PATERNAL_AUNT_UNCLE = "paternal_aunt_uncle"
    COUSIN = "cousin"
    OTHER = "other"


class FamilySide(str, Enum):
    MATERNAL = "maternal"
    PATERNAL = "paternal"
    UNSPECIFIED = "unspecified"


class FamilyOfParent(str, Enum):
    PARENT1 = "parent1"
    PARENT2 = "parent2"
    UNSPECIFIED = "unspecified"


class PreviousChildStatus(str, Enum):
    AFFECTED = "affected"
    UNAFFECTED = "unaffected"
    CARRIER = "carrier"
    UNKNOWN = "unknown"


class PreviousChildOutcome(str, Enum):
    LIVE_BIRTH = "live_birth"
    STILLBIRTH = "stillbirth"
    MISCARRIAGE = "miscarriage"
    TERMINATION = "termination"
    UNKNOWN = "unknown"


class FamilyContextSource(str, Enum):
    AFFECTED_RELATIVE = "affected_relative"
    PREVIOUS_CHILD = "previous_child"


class FamilyContextMatchBasis(str, Enum):
    GENE = "gene"
    CONDITION = "condition"
    GENE_AND_CONDITION = "gene_and_condition"


class FindingType(str, Enum):
    SHARED_VARIANT = "shared_variant"
    PARENT_ONLY = "parent_only"
    SAME_GENE_DIFFERENT_VARIANT = "same_gene_different_variant"
    UNCERTAIN_VARIANT = "uncertain_variant"
    UNASSIGNED_VARIANT = "unassigned_variant"


class FindingEligibility(str, Enum):
    ELIGIBLE = "eligible"
    NOT_CALCULABLE = "not_calculable"
    EXCLUDED = "excluded"
    PENDING_EVALUATION = "pending_evaluation"


class EligibilityReason(str, Enum):
    CALCULATED = "calculated"
    CALCULATED_TRANSMISSION_ONLY = "calculated_transmission_only"
    UNCERTAIN_CLASSIFICATION = "uncertain_classification"
    NO_GENE_ASSIGNED = "no_gene_assigned"
    INHERITANCE_UNKNOWN = "inheritance_unknown"
    PARENT_GENOTYPE_UNKNOWN = "parent_genotype_unknown"
    OTHER_PARENT_STATUS_UNKNOWN = "other_parent_status_unknown"
    OTHER_PARENT_UNCERTAIN_VARIANT = "other_parent_uncertain_variant"
    PENDING_COMPOUND_HET_EVALUATION = "pending_compound_het_evaluation"
    ENGINE_NOT_CALCULABLE = "engine_not_calculable"
    COMPOUND_HET_CONDITION_MISMATCH = "compound_het_condition_mismatch"
    COMPOUND_HET_EVIDENCE_MISSING = "compound_het_evidence_missing"
    PHASE_UNRESOLVED = "phase_unresolved"


class VcfSkipReason(str, Enum):
    MALFORMED_LINE = "malformed_line"
    INVALID_POSITION = "invalid_position"
    INVALID_CHROMOSOME = "invalid_chromosome"
    INVALID_ALLELE = "invalid_allele"
    SYMBOLIC_ALLELE = "symbolic_allele"
    REF_EQUALS_ALT = "ref_equals_alt"
    NO_GENOTYPE_FIELD = "no_genotype_field"
    NO_CALL = "no_call"
    PARTIAL_NO_CALL = "partial_no_call"
    UNSUPPORTED_PLOIDY = "unsupported_ploidy"
    FILTER_FAILED = "filter_failed"
    LOW_DEPTH = "low_depth"
    LOW_GENOTYPE_QUALITY = "low_genotype_quality"
    DUPLICATE_RECORD = "duplicate_record"


# ============================================================
# VARIANT DATA
# ============================================================

class GeneticVariant(BaseModel):
    """
    Structured representation of a variant belonging to one parent.
    """

    gene: str = Field(
        ...,
        description="Gene symbol, e.g. HBB"
    )

    chromosome: Optional[str] = None
    position: Optional[int] = None

    reference: Optional[str] = None
    alternate: Optional[str] = None

    variant_name: Optional[str] = Field(
        default=None,
        description="HGVS or other normalized variant representation"
    )

    zygosity: Zygosity = Zygosity.UNKNOWN

    classification: VariantClassification = (
        VariantClassification.UNKNOWN
    )

    condition: Optional[str] = Field(
        default=None,
        description="Associated genetic condition"
    )

    inheritance: Optional[str] = Field(
        default=None,
        description="Known inheritance pattern of the associated condition"
    )

    evidence_sources: List[str] = Field(
        default_factory=list,
        description="Sources such as ClinVar, OMIM, Orphanet"
    )

    source_id: Optional[str] = None
    genotype: Optional[str] = None
    phased: Optional[bool] = None
    quality: Optional[float] = None
    filter_status: Optional[str] = None
    read_depth: Optional[int] = None
    genotype_quality: Optional[int] = None
    multiallelic_site: bool = False
    candidate_genes: List[str] = Field(default_factory=list)
    original_representation: Optional[str] = None


# ============================================================
# VCF PARSE RESULT
# ============================================================

class SkippedVcfRecord(BaseModel):
    line_number: int
    reason: VcfSkipReason
    detail: str


class VcfParseResult(BaseModel):
    variants: List[GeneticVariant] = Field(default_factory=list)
    genome_build: str = "unknown"
    genome_build_evidence: Optional[str] = None
    sample_name: Optional[str] = None
    samples_in_file: List[str] = Field(default_factory=list)
    records_read: int = 0
    reference_genotype_records: int = 0
    skipped: List[SkippedVcfRecord] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)

    def skipped_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for skipped_record in self.skipped:
            key = skipped_record.reason.value
            counts[key] = counts.get(key, 0) + 1
        return counts


# ============================================================
# PARENT GENETIC PROFILE
# ============================================================

class ParentGeneticProfile(BaseModel):
    """
    Genetic information for one prospective parent.
    """

    parent_id: str

    sex: ParentSex = ParentSex.UNKNOWN

    variants: List[GeneticVariant] = Field(
        default_factory=list
    )

    tested_negative_genes: List[str] = Field(
        default_factory=list,
        description=(
            "Gene symbols for which this parent has an explicit negative "
            "test result for pathogenic variants. Absence of a variant in "
            "a VCF is NOT treated as a negative result."
        ),
    )


# ============================================================
# FAMILY HISTORY
# ============================================================

class FamilyHistoryEntry(BaseModel):
    """
    Structured information about one family member.
    """

    relationship: str = Field(
        ...,
        description=(
            "Relationship to the parent, e.g. "
            "sibling, uncle, grandparent"
        )
    )

    sex: ParentSex = ParentSex.UNKNOWN

    health_status: HealthStatus = HealthStatus.UNKNOWN

    condition: Optional[str] = None

    known_variant: Optional[str] = None

    inheritance_pattern: Optional[str] = None

    notes: Optional[str] = None

    side: FamilySide = FamilySide.UNSPECIFIED

    of_parent: FamilyOfParent = FamilyOfParent.UNSPECIFIED

    gene: Optional[str] = None

    variant: Optional[str] = None

    genetically_confirmed: Optional[bool] = None


# ============================================================
# CONSANGUINITY INFORMATION
# ============================================================

class ConsanguinityInfo(BaseModel):
    """
    Biological relationship information between the two parents.
    """

    relationship: ConsanguinityType = ConsanguinityType.UNKNOWN

    description: Optional[str] = Field(
        default=None,
        description=(
            "Additional description if relationship is 'other'"
        )
    )

    user_inbreeding_coefficient: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=0.5,
        description=(
            "User-supplied offspring inbreeding coefficient, honored "
            "only when relationship is 'other'"
        ),
    )

    relationship_notes: Optional[str] = Field(
        default=None,
        max_length=200,
        description=(
            "Optional notes about the reported relationship, honored "
            "only when relationship is 'other'"
        ),
    )


class ConsanguinityContext(BaseModel):
    """
    Pure relationship-based context summary. Never used to alter
    calculated probabilities.
    """

    relationship: str

    label: str

    basis: Literal[
        "relationship_expectation",
        "user_supplied",
        "none",
    ] = "none"

    expected_parental_relatedness: Optional[float] = None

    expected_parental_relatedness_text: Optional[str] = None

    expected_offspring_inbreeding_coefficient: Optional[float] = None

    expected_offspring_inbreeding_coefficient_text: Optional[str] = None

    interpretation: List[str] = Field(
        default_factory=list
    )

    caveats: List[str] = Field(
        default_factory=list
    )


# ============================================================
# PREVIOUS PREGNANCY / CHILD INFORMATION
# ============================================================

class PreviousChildHistory(BaseModel):
    """
    Information about a previous child relevant to
    inherited-condition assessment.
    """

    condition: Optional[str] = None

    affected: bool = False

    genetically_confirmed: Optional[bool] = None

    known_variant: Optional[str] = None

    notes: Optional[str] = None

    status: PreviousChildStatus = PreviousChildStatus.UNKNOWN

    outcome: PreviousChildOutcome = PreviousChildOutcome.UNKNOWN

    sex: ParentSex = ParentSex.UNKNOWN

    gene: Optional[str] = None

    variant: Optional[str] = None


# ============================================================
# COMPLETE MODULE 4 REQUEST
# ============================================================

class OffspringRiskAssessmentRequest(BaseModel):
    """
    Main structured input for Module 4.
    """

    parent1: ParentGeneticProfile

    parent2: ParentGeneticProfile

    family_history: List[FamilyHistoryEntry] = Field(
        default_factory=list
    )

    consanguinity: ConsanguinityInfo = Field(
        default_factory=ConsanguinityInfo
    )

    previous_children: List[PreviousChildHistory] = Field(
        default_factory=list
    )

    known_or_suspected_condition: Optional[str] = None


# ============================================================
# RISK RESULT
# ============================================================

class OffspringRiskResult(BaseModel):
    """
    Result for one disease/condition.
    """

    gene: Optional[str] = None

    condition: str

    inheritance: str

    parent1_status: str

    parent2_status: str

    affected_probability: float

    carrier_probability: float

    unaffected_probability: float

    evidence_sources: List[str] = Field(
        default_factory=list
    )

    explanation: str

    finding_id: Optional[str] = None


# ============================================================
# FINDINGS / EVIDENCE MODEL
# ============================================================

class FindingVariant(BaseModel):
    """
    Summary of one variant inside a risk finding.
    """

    variant_id: Optional[str] = None

    gene: Optional[str] = None

    variant_name: Optional[str] = None

    classification: VariantClassification = (
        VariantClassification.UNKNOWN
    )

    zygosity: Zygosity = Zygosity.UNKNOWN

    genotype: Optional[str] = None

    condition: Optional[str] = None

    inheritance: Optional[str] = None

    evidence_sources: List[str] = Field(
        default_factory=list
    )

    quality: Optional[float] = None

    filter_status: Optional[str] = None

    read_depth: Optional[int] = None

    original_representation: Optional[str] = None


class FindingCalculation(BaseModel):
    """
    Detailed offspring calculation attached to an eligible finding.
    """

    parent1_genotype: str = "unknown"

    parent2_genotype: str = "unknown"

    genotype_probabilities: dict[str, float] = Field(
        default_factory=dict
    )

    by_offspring_sex: dict[str, dict[str, float]] = Field(
        default_factory=dict
    )

    affected_probability: Optional[float] = None

    carrier_probability: Optional[float] = None

    unaffected_probability: Optional[float] = None

    clinical_affected_probability: Optional[float] = None

    transmission_probability: Optional[float] = None

    assumptions: List[str] = Field(
        default_factory=list
    )

    trace: List[str] = Field(
        default_factory=list
    )


class FamilyContextItem(BaseModel):
    """
    One family-history entry linked to a genetic finding as context.

    Descriptions are factual, non-numeric narrative text and never
    encode a probability.
    """

    source: FamilyContextSource

    description: str

    gene: Optional[str] = None

    condition: Optional[str] = None

    relationship: Optional[str] = None

    of_parent: FamilyOfParent = FamilyOfParent.UNSPECIFIED

    genetically_confirmed: Optional[bool] = None

    match_basis: Optional[FamilyContextMatchBasis] = None


class RohRunModel(BaseModel):
    """
    One called run of homozygosity on an autosome.
    """

    chromosome: str

    start: int

    end: int

    length_bp: int

    n_sites: int

    n_het_tolerated: int = 0


class RohCandidateModel(BaseModel):
    """
    Neutral note for a homozygous qualifying variant inside a parent's run.

    This is genomic context only and never a risk calculation.
    """

    gene: Optional[str] = None

    variant_id: str

    condition: Optional[str] = None

    run_chromosome: str

    run_start: int

    run_end: int

    run_length_bp: int

    note: str


class RohSummaryModel(BaseModel):
    """
    Per-parent runs-of-homozygosity summary as genomic evidence context.

    F_ROH is each parent's own autozygosity measure and does not alter
    calculated offspring probabilities.
    """

    parent: Literal["parent1", "parent2"]

    sample_name: Optional[str] = None

    genome_build: str = "unknown"

    genome_build_evidence: Optional[str] = None

    length_source: Optional[
        Literal["vcf_header", "reference_table"]
    ] = None

    autosome_length_bp: Optional[int] = None

    parameters: dict[
        str, int | float | bool | str | None
    ] = Field(default_factory=dict)

    runs: List[RohRunModel] = Field(default_factory=list)

    total_roh_bp: int = 0

    n_runs: int = 0

    longest_run_bp: int = 0

    size_class_counts: dict[str, int] = Field(
        default_factory=dict
    )

    totals: dict[str, object] = Field(default_factory=dict)

    f_roh: Optional[float] = None

    f_roh_text: Optional[str] = None

    f_roh_unavailable_reason: Optional[str] = None

    data_sufficient: bool = False

    sites_kept: int = 0

    skipped_counts: dict[str, int] = Field(
        default_factory=dict
    )

    candidates: List[RohCandidateModel] = Field(
        default_factory=list
    )

    caveats: List[str] = Field(default_factory=list)

    warnings: List[str] = Field(default_factory=list)


class BayesianEstimateModel(BaseModel):
    """
    One model-based Bayesian carrier-prior estimate attached to a finding.

    Estimates are strictly separate from deterministic eligibility,
    calculations, risks, and recommendations. They rely on user-supplied
    population carrier frequencies and explicit assumptions.
    """

    scenario: Literal[
        "population_prior",
        "residual_after_negative_test",
        "relationship_prior",
    ]

    label: Optional[str] = None

    prior_carrier_probability: float

    posterior_or_used_carrier_probability: float

    affected_probability: float

    carrier_probability: float

    unaffected_probability: float

    inputs: dict[str, object] = Field(default_factory=dict)

    source: dict[str, object] = Field(default_factory=dict)

    assumptions: List[str] = Field(default_factory=list)

    trace: List[str] = Field(default_factory=list)


class BayesianEstimateSummary(BaseModel):
    """
    Flattened Bayesian estimate summary for response-level display.

    These entries are annotations only and never enter ``risks``,
    ``shared_risk_count``, interventions, or legacy risk fields.
    """

    finding_id: str

    gene: Optional[str] = None

    condition: Optional[str] = None

    scenario: Literal[
        "population_prior",
        "residual_after_negative_test",
        "relationship_prior",
    ]

    affected_probability: float

    carrier_probability: float

    unaffected_probability: float

    prior_text: str

    source_text: str

    headline_caveat: str


class RiskFinding(BaseModel):
    """
    A structured, evidence-aware finding produced by the
    Module 4 pipeline.
    """

    finding_id: str

    finding_type: FindingType

    gene: Optional[str] = None

    condition: Optional[str] = None

    inheritance: Optional[str] = None

    inheritance_source: Optional[str] = None

    parent1_status: Optional[str] = None

    parent2_status: Optional[str] = None

    parent1_variants: List[FindingVariant] = Field(
        default_factory=list
    )

    parent2_variants: List[FindingVariant] = Field(
        default_factory=list
    )

    eligibility: FindingEligibility

    reason_code: EligibilityReason

    reason: str

    calculation: Optional[FindingCalculation] = None

    caveats: List[str] = Field(
        default_factory=list
    )

    missing_evidence: List[str] = Field(
        default_factory=list
    )

    family_context: List[FamilyContextItem] = Field(
        default_factory=list
    )

    family_history_supports: Optional[bool] = None

    consanguinity_context: List[str] = Field(
        default_factory=list
    )

    roh_context: List[str] = Field(
        default_factory=list
    )

    bayesian_estimates: List[BayesianEstimateModel] = Field(
        default_factory=list
    )


class VcfParseSummary(BaseModel):
    """
    Parsing diagnostics for one parental VCF file.
    """

    parent: Literal["parent1", "parent2"]

    sample_name: Optional[str] = None

    genome_build: str = "unknown"

    genome_build_evidence: Optional[str] = None

    records_read: int = 0

    variants_returned: int = 0

    reference_genotype_records: int = 0

    skipped_counts: dict[str, int] = Field(
        default_factory=dict
    )

    warnings: List[str] = Field(
        default_factory=list
    )


class AnnotationSummary(BaseModel):
    """
    Annotation outcome summary for one parent.
    """

    parent: Literal["parent1", "parent2"]

    variants_total: int = 0

    annotated: int = 0

    not_found: int = 0

    failed: int = 0

    annotation_source: Optional[str] = None

    assembly: Optional[str] = None


class CarrierFrequencyStatus(BaseModel):
    """
    Read-only carrier-frequency configuration summary without local paths.
    """

    configured: bool = False

    file_name: Optional[str] = None

    versions: List[str] = Field(default_factory=list)

    row_count: int = 0

    population_count: int = 0

    error: Optional[str] = None


class AnnotationStatusResponse(BaseModel):
    """
    Read-only summary of the configured annotation source and limits.
    """

    configured: bool

    source: Literal["offline_index", "live_clinvar", "none"]

    index_file_name: Optional[str] = None

    indexed_at: Optional[str] = None

    row_counts: dict[str, int] = Field(default_factory=dict)

    source_file_names: List[str] = Field(default_factory=list)

    error: Optional[str] = None

    default_assembly: str = "GRCh38"

    live_clinvar_enabled: bool = False

    max_vcf_mb: float = 50.0

    carrier_frequencies: CarrierFrequencyStatus = Field(
        default_factory=CarrierFrequencyStatus
    )

    llm_enabled: bool = False


class Explanation(BaseModel):
    """
    Grounded plain-language explanation of an assessment response.

    The explanation never changes computed probabilities, classifications,
    inheritance models, or recommendations.
    """

    text: str

    method: Literal["llm", "template"]

    validated: bool

    problems: List[str] = Field(default_factory=list)

    provider_error: Optional[str] = None


# ============================================================
# INTERVENTION / PRECONCEPTION RECOMMENDATION
# ============================================================

class InterventionRecommendation(BaseModel):
    """
    Evidence-aware preconception or clinical follow-up option.

    These recommendations are intended for decision support and
    are not medical prescriptions.
    """

    option: str

    reason: str


class InterventionAssessment(BaseModel):
    """
    Structured decision-support information generated from
    an identified genetic risk.
    """

    condition: str

    inheritance: str

    classification: str

    recommendations: List[InterventionRecommendation] = Field(
        default_factory=list
    )

    disclaimer: str


# ============================================================
# COMPLETE MODULE 4 RESPONSE
# ============================================================

class OffspringRiskAssessmentResponse(BaseModel):
    """
    Complete Module 4 offspring genetic risk assessment.
    """

    assessment_id: Optional[str] = None

    status: str

    risks: List[OffspringRiskResult] = Field(
        default_factory=list
    )

    interventions: List[InterventionAssessment] = Field(
        default_factory=list,
        description=(
            "Evidence-aware preconception and clinical follow-up "
            "options associated with identified genetic risks"
        ),
    )

    shared_risk_count: int = 0

    uncertain_variant_count: int = 0

    compound_heterozygous_candidates: List[str] = Field(
        default_factory=list,
        description=(
            "Potential same-gene/different-variant pairs "
            "requiring further analysis"
        ),
    )

    consanguinity_context: Optional[str] = None

    consanguinity_summary: Optional[ConsanguinityContext] = None

    roh_summaries: List[RohSummaryModel] = Field(
        default_factory=list
    )

    roh_computed: bool = False

    estimated_risks: List[BayesianEstimateSummary] = Field(
        default_factory=list
    )

    bayesian_estimates_computed: bool = False

    carrier_frequency_source: Optional[str] = None

    family_history_context: List[str] = Field(
        default_factory=list,
        description=(
            "Structured summaries of reported "
            "family-history information"
        ),
    )

    unmatched_family_history: List[FamilyContextItem] = Field(
        default_factory=list,
        description=(
            "Family-history entries that could not be linked to any "
            "genetic finding"
        ),
    )

    limitations: List[str] = Field(
        default_factory=list
    )

    findings: List[RiskFinding] = Field(
        default_factory=list
    )

    parsing_summaries: List[VcfParseSummary] = Field(
        default_factory=list
    )

    annotation_summaries: List[AnnotationSummary] = Field(
        default_factory=list
    )

    warnings: List[str] = Field(
        default_factory=list
    )

    unclassified_variant_count: int = 0

    parent_comparison_counts: dict[str, int] = Field(
        default_factory=dict
    )


# ============================================================
# INTERNAL VARIANT RISK RESULT
# ============================================================

class VariantRiskResult(BaseModel):
    """
    Internal variant-level risk result used by the
    Module 4 risk calculation pipeline.
    """

    chromosome: Optional[str] = None

    position: Optional[int] = None

    reference: Optional[str] = None

    alternate: Optional[str] = None

    # --------------------------------------------------------
    # Variant annotation
    # --------------------------------------------------------

    gene: Optional[str] = None

    variant_name: Optional[str] = None

    condition: Optional[str] = None

    inheritance: Optional[str] = None

    classification: VariantClassification = (
        VariantClassification.UNKNOWN
    )

    evidence_sources: List[str] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Parent genetic status
    # --------------------------------------------------------

    parent1_status: str

    parent2_status: str

    # --------------------------------------------------------
    # Offspring probability
    # --------------------------------------------------------

    affected_probability: float = Field(
        ge=0.0,
        le=1.0
    )

    carrier_probability: float = Field(
        ge=0.0,
        le=1.0
    )

    unaffected_probability: float = Field(
        ge=0.0,
        le=1.0
    )

    explanation: Optional[str] = None