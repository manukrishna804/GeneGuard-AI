export type ParentId = 'parent1' | 'parent2';
export type ParentSex = 'male' | 'female' | 'unknown';
export type ConfirmedValue = 'yes' | 'no' | 'unknown';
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
  source: string;
  description: string;
  gene?: string | null;
  condition?: string | null;
  relationship?: string | null;
  of_parent?: string | null;
  genetically_confirmed?: boolean | null;
  match_basis?: string | null;
}
export interface OffspringRiskResult {
  finding_id?: string | null;
  gene?: string | null;
  condition?: string | null;
  inheritance?: string | null;
  parent1_status?: string | null;
  parent2_status?: string | null;
  affected_probability: number;
  carrier_probability: number;
  unaffected_probability: number;
  evidence_sources?: string[];
  explanation?: string | null;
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
}
export interface FindingCalculation {
  parent1_genotype?: string | null;
  parent2_genotype?: string | null;
  genotype_probabilities?: Record<string, number> | null;
  by_offspring_sex?: Record<string, Record<string, number>> | null;
  affected_probability?: number | null;
  carrier_probability?: number | null;
  unaffected_probability?: number | null;
  clinical_affected_probability?: number | null;
  transmission_probability?: number | null;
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
  expected_parental_relatedness_text?: string | null;
  expected_offspring_inbreeding_coefficient_text?: string | null;
  interpretation?: string[];
  caveats?: string[];
}
export interface RohSummaryModel {
  parent: ParentId;
  genome_build?: string;
  data_sufficient?: boolean;
  n_runs?: number;
  total_roh_bp?: number;
  longest_run_bp?: number;
  f_roh?: number | null;
  f_roh_text?: string | null;
  f_roh_unavailable_reason?: string | null;
}
export interface BayesianEstimateSummary {
  finding_id: string;
  gene?: string | null;
  condition?: string | null;
  scenario: BayesianScenario;
  affected_probability: number;
  carrier_probability?: number;
  unaffected_probability?: number;
  prior_text?: string;
  source_text?: string;
  headline_caveat: string;
}
export interface VcfParseSummary {
  parent: ParentId;
  sample_name?: string | null;
  genome_build?: string;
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
  population_count?: number;
  row_count?: number;
  error?: string | null;
}
export interface AnnotationStatusResponse {
  configured: boolean;
  source: 'offline_index' | 'live_clinvar' | 'none';
  indexed_at?: string | null;
  default_assembly: string;
  max_vcf_mb: number;
  carrier_frequencies?: CarrierFrequencyStatus;
  llm_enabled?: boolean;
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
  risks?: OffspringRiskResult[];
  findings?: RiskFinding[];
  interventions: InterventionAssessment[];
  shared_risk_count?: number;
  uncertain_variant_count: number;
  unclassified_variant_count?: number;
  compound_heterozygous_candidates: string[];
  consanguinity_context?: string | null;
  consanguinity_summary?: ConsanguinityContext | null;
  family_history_context?: string[];
  unmatched_family_history?: FamilyContextItem[];
  limitations: string[];
  warnings?: string[];
  parsing_summaries?: VcfParseSummary[];
  annotation_summaries?: AnnotationSummary[];
  roh_summaries?: RohSummaryModel[];
  roh_computed?: boolean;
  estimated_risks?: BayesianEstimateSummary[];
  bayesian_estimates_computed?: boolean;
  carrier_frequency_source?: string | null;
  parent_comparison_counts?: Record<string, number>;
}
export interface FamilyHistoryPayload {
  relationship: string;
  health_status: 'affected';
  condition?: string;
  gene?: string;
  genetically_confirmed?: boolean;
}
export interface PreviousChildPayload {
  affected: boolean;
  status: 'affected';
  condition?: string;
  gene?: string;
  genetically_confirmed?: boolean;
}
export interface FamilyHistoryFormEntry {
  relationship: string;
  condition: string;
  gene: string;
  genetically_confirmed: ConfirmedValue;
}
export interface PreviousChildFormEntry {
  enabled: boolean;
  condition: string;
  gene: string;
  genetically_confirmed: ConfirmedValue;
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
  previousChild: PreviousChildFormEntry;
}
export type FieldErrors = Record<string, string>;
