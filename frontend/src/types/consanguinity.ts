export type ParentId = 'parent1' | 'parent2';
export type ParentSex = 'male' | 'female' | 'unknown';
export type Zygosity = 'homozygous' | 'heterozygous' | 'hemizygous' | 'unknown';
export type VariantClassification =
  | 'pathogenic'
  | 'likely_pathogenic'
  | 'vus'
  | 'likely_benign'
  | 'benign'
  | 'unknown';

export type ConsanguinityType =
  | 'unrelated'
  | 'first_cousin'
  | 'second_cousin'
  | 'third_cousin'
  | 'first_cousin_once_removed'
  | 'second_cousin_once_removed'
  | 'double_first_cousin'
  | 'half_sibling'
  | 'uncle_niece'
  | 'other'
  | 'unknown';

export type HealthStatus = 'affected' | 'unaffected' | 'unknown';
export type FamilySide = 'maternal' | 'paternal' | 'unspecified';
export type FamilyOfParent = 'parent1' | 'parent2' | 'unspecified';
export type PreviousChildStatus = 'affected' | 'unaffected' | 'carrier' | 'unknown';
export type PreviousChildOutcome =
  | 'live_birth'
  | 'stillbirth'
  | 'miscarriage'
  | 'termination'
  | 'unknown';
export type FamilyContextSource = 'affected_relative' | 'previous_child';
export type FamilyContextMatchBasis = 'gene' | 'condition' | 'gene_and_condition';
export type FindingType =
  | 'shared_variant'
  | 'parent_only'
  | 'same_gene_different_variant'
  | 'uncertain_variant'
  | 'unassigned_variant';
export type FindingEligibility =
  | 'eligible'
  | 'not_calculable'
  | 'excluded'
  | 'pending_evaluation';
export type EligibilityReason =
  | 'calculated'
  | 'calculated_transmission_only'
  | 'uncertain_classification'
  | 'no_gene_assigned'
  | 'inheritance_unknown'
  | 'parent_genotype_unknown'
  | 'other_parent_status_unknown'
  | 'other_parent_uncertain_variant'
  | 'pending_compound_het_evaluation'
  | 'engine_not_calculable'
  | 'compound_het_condition_mismatch'
  | 'compound_het_evidence_missing'
  | 'phase_unresolved';
export type BayesianScenario =
  | 'population_prior'
  | 'residual_after_negative_test'
  | 'relationship_prior';

export interface FamilyContextItem {
  source: FamilyContextSource;
  description: string;
  gene?: string | null;
  condition?: string | null;
  relationship?: string | null;
  of_parent?: FamilyOfParent;
  genetically_confirmed?: boolean | null;
  match_basis?: FamilyContextMatchBasis | null;
}

export interface FindingVariant {
  variant_id?: string | null;
  gene?: string | null;
  variant_name?: string | null;
  classification?: VariantClassification;
  zygosity?: Zygosity;
  genotype?: string | null;
  condition?: string | null;
  inheritance?: string | null;
  evidence_sources?: string[];
  quality?: number | null;
  filter_status?: string | null;
  read_depth?: number | null;
  original_representation?: string | null;
}

export interface FindingCalculation {
  parent1_genotype?: string;
  parent2_genotype?: string;
  genotype_probabilities?: Record<string, number>;
  by_offspring_sex?: Record<string, Record<string, number>>;
  affected_probability?: number | null;
  carrier_probability?: number | null;
  unaffected_probability?: number | null;
  clinical_affected_probability?: number | null;
  transmission_probability?: number | null;
  assumptions?: string[];
  trace?: string[];
}

export interface BayesianEstimateModel {
  scenario: BayesianScenario;
  label?: string | null;
  prior_carrier_probability: number;
  posterior_or_used_carrier_probability: number;
  affected_probability: number;
  carrier_probability: number;
  unaffected_probability: number;
  inputs?: Record<string, unknown>;
  source?: Record<string, unknown>;
  assumptions?: string[];
  trace?: string[];
}

export interface RiskFinding {
  finding_id: string;
  finding_type: FindingType;
  gene?: string | null;
  condition?: string | null;
  inheritance?: string | null;
  inheritance_source?: string | null;
  parent1_status?: string | null;
  parent2_status?: string | null;
  parent1_variants?: FindingVariant[];
  parent2_variants?: FindingVariant[];
  eligibility: FindingEligibility;
  reason_code: EligibilityReason;
  reason: string;
  calculation?: FindingCalculation | null;
  caveats?: string[];
  missing_evidence?: string[];
  family_context?: FamilyContextItem[];
  family_history_supports?: boolean | null;
  consanguinity_context?: string[];
  roh_context?: string[];
  bayesian_estimates?: BayesianEstimateModel[];
}

export interface OffspringRiskResult {
  gene?: string | null;
  condition: string;
  inheritance: string;
  parent1_status: string;
  parent2_status: string;
  affected_probability: number;
  carrier_probability: number;
  unaffected_probability: number;
  evidence_sources?: string[];
  explanation: string;
  finding_id?: string | null;
}

export interface InterventionRecommendation {
  option: string;
  reason: string;
}

export interface InterventionAssessment {
  condition: string;
  inheritance: string;
  classification: string;
  recommendations?: InterventionRecommendation[];
  disclaimer: string;
}

export interface ConsanguinityContext {
  relationship: string;
  label: string;
  basis: 'relationship_expectation' | 'user_supplied' | 'none';
  expected_parental_relatedness?: number | null;
  expected_parental_relatedness_text?: string | null;
  expected_offspring_inbreeding_coefficient?: number | null;
  expected_offspring_inbreeding_coefficient_text?: string | null;
  interpretation?: string[];
  caveats?: string[];
}

export interface RohRunModel {
  chromosome: string;
  start: number;
  end: number;
  length_bp: number;
  n_sites: number;
  n_het_tolerated?: number;
}

export interface RohCandidateModel {
  gene?: string | null;
  variant_id: string;
  condition?: string | null;
  run_chromosome: string;
  run_start: number;
  run_end: number;
  run_length_bp: number;
  note: string;
}

export interface RohSummaryModel {
  parent: ParentId;
  sample_name?: string | null;
  genome_build?: string;
  genome_build_evidence?: string | null;
  length_source?: 'vcf_header' | 'reference_table' | null;
  autosome_length_bp?: number | null;
  parameters?: Record<string, string | number | boolean | null>;
  runs?: RohRunModel[];
  total_roh_bp?: number;
  n_runs?: number;
  longest_run_bp?: number;
  size_class_counts?: Record<string, number>;
  totals?: Record<string, unknown>;
  f_roh?: number | null;
  f_roh_text?: string | null;
  f_roh_unavailable_reason?: string | null;
  data_sufficient?: boolean;
  sites_kept?: number;
  skipped_counts?: Record<string, number>;
  candidates?: RohCandidateModel[];
  caveats?: string[];
  warnings?: string[];
}

export interface BayesianEstimateSummary {
  finding_id: string;
  gene?: string | null;
  condition?: string | null;
  scenario: BayesianScenario;
  affected_probability: number;
  carrier_probability: number;
  unaffected_probability: number;
  prior_text: string;
  source_text: string;
  headline_caveat: string;
}

export interface VcfParseSummary {
  parent: ParentId;
  sample_name?: string | null;
  genome_build?: string;
  genome_build_evidence?: string | null;
  records_read?: number;
  variants_returned?: number;
  reference_genotype_records?: number;
  skipped_counts?: Record<string, number>;
  warnings?: string[];
}

export interface AnnotationSummary {
  parent: ParentId;
  variants_total?: number;
  annotated?: number;
  not_found?: number;
  failed?: number;
  annotation_source?: string | null;
  assembly?: string | null;
}

export interface CarrierFrequencyStatus {
  configured: boolean;
  file_name?: string | null;
  versions?: string[];
  row_count?: number;
  population_count?: number;
  error?: string | null;
}

export interface AnnotationStatusResponse {
  configured: boolean;
  source: 'offline_index' | 'live_clinvar' | 'none';
  index_file_name?: string | null;
  indexed_at?: string | null;
  row_counts?: Record<string, number>;
  source_file_names?: string[];
  error?: string | null;
  default_assembly: string;
  live_clinvar_enabled: boolean;
  max_vcf_mb: number;
  carrier_frequencies?: CarrierFrequencyStatus;
  llm_enabled: boolean;
}

export interface Explanation {
  text: string;
  method: 'llm' | 'template';
  validated: boolean;
  problems?: string[];
  provider_error?: string | null;
}

export interface OffspringRiskAssessmentResponse {
  assessment_id?: string | null;
  status: string;
  risks: OffspringRiskResult[];
  interventions: InterventionAssessment[];
  shared_risk_count: number;
  uncertain_variant_count: number;
  compound_heterozygous_candidates: string[];
  consanguinity_context?: string | null;
  family_history_context: string[];
  limitations: string[];
  consanguinity_summary?: ConsanguinityContext | null;
  roh_summaries?: RohSummaryModel[];
  roh_computed?: boolean;
  estimated_risks?: BayesianEstimateSummary[];
  bayesian_estimates_computed?: boolean;
  carrier_frequency_source?: string | null;
  unmatched_family_history?: FamilyContextItem[];
  findings?: RiskFinding[];
  parsing_summaries?: VcfParseSummary[];
  annotation_summaries?: AnnotationSummary[];
  warnings?: string[];
  unclassified_variant_count?: number;
  parent_comparison_counts?: Record<string, number>;
}

export interface FamilyHistoryPayload {
  relationship: string;
  sex?: ParentSex;
  health_status?: HealthStatus;
  condition?: string;
  known_variant?: string;
  inheritance_pattern?: string;
  notes?: string;
  side?: FamilySide;
  of_parent?: FamilyOfParent;
  gene?: string;
  variant?: string;
  genetically_confirmed?: boolean | null;
}

export interface PreviousChildPayload {
  condition?: string;
  affected: boolean;
  genetically_confirmed?: boolean | null;
  known_variant?: string;
  notes?: string;
  status?: PreviousChildStatus;
  outcome?: PreviousChildOutcome;
  sex?: ParentSex;
  gene?: string;
  variant?: string;
}

export interface FamilyHistoryFormEntry {
  relationship: string;
  sex: ParentSex;
  health_status: HealthStatus;
  condition: string;
  known_variant: string;
  inheritance_pattern: string;
  notes: string;
  side: FamilySide;
  of_parent: FamilyOfParent;
  gene: string;
  variant: string;
  genetically_confirmed: 'yes' | 'no' | 'unknown';
}

export interface PreviousChildFormEntry {
  condition: string;
  status: PreviousChildStatus;
  outcome: PreviousChildOutcome;
  sex: ParentSex;
  known_variant: string;
  notes: string;
  gene: string;
  variant: string;
  genetically_confirmed: 'yes' | 'no' | 'unknown';
}

export interface AssessmentFormValues {
  relationship: ConsanguinityType;
  userInbreedingCoefficient: string;
  relationshipNotes: string;
  parent1Sex: ParentSex;
  parent2Sex: ParentSex;
  parent1TestedNegativeGenes: string;
  parent2TestedNegativeGenes: string;
  population: string;
  familyHistory: FamilyHistoryFormEntry[];
  previousChildren: PreviousChildFormEntry[];
  penetrance: string;
  computeRoh: boolean;
  rohMinLengthMb: string;
  rohMinSites: string;
  requirePass: boolean;
  minDepth: string;
  minGenotypeQuality: string;
  parent1Sample: string;
  parent2Sample: string;
}

export type FieldErrors = Record<string, string>;

