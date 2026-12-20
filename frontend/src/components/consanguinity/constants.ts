import type {
  BayesianScenario,
  ConsanguinityType,
  EligibilityReason,
  FamilyOfParent,
  FamilySide,
  FindingEligibility,
  FindingType,
  HealthStatus,
  ParentSex,
  PreviousChildOutcome,
  PreviousChildStatus,
  VariantClassification,
  Zygosity,
} from '../../types/consanguinity';

export const RELATIONSHIP_OPTIONS: ReadonlyArray<{
  value: ConsanguinityType;
  label: string;
}> = [
  { value: 'unknown', label: 'Unknown / not reported' },
  { value: 'unrelated', label: 'Unrelated' },
  { value: 'first_cousin', label: 'First cousins' },
  { value: 'second_cousin', label: 'Second cousins' },
  { value: 'third_cousin', label: 'Third cousins' },
  { value: 'first_cousin_once_removed', label: 'First cousins once removed' },
  { value: 'second_cousin_once_removed', label: 'Second cousins once removed' },
  { value: 'double_first_cousin', label: 'Double first cousins' },
  { value: 'half_sibling', label: 'Half-siblings' },
  { value: 'uncle_niece', label: 'Uncle/niece or aunt/nephew' },
  { value: 'other', label: 'Other' },
];

export const SEX_OPTIONS: ReadonlyArray<{ value: ParentSex; label: string }> = [
  { value: 'unknown', label: 'Unknown / not reported' },
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
];

export const HEALTH_STATUS_OPTIONS: ReadonlyArray<{
  value: HealthStatus;
  label: string;
}> = [
  { value: 'unknown', label: 'Unknown' },
  { value: 'affected', label: 'Affected' },
  { value: 'unaffected', label: 'Unaffected' },
];

export const SIDE_OPTIONS: ReadonlyArray<{ value: FamilySide; label: string }> = [
  { value: 'unspecified', label: 'Unspecified' },
  { value: 'maternal', label: 'Maternal side' },
  { value: 'paternal', label: 'Paternal side' },
];

export const OF_PARENT_OPTIONS: ReadonlyArray<{
  value: FamilyOfParent;
  label: string;
}> = [
  { value: 'unspecified', label: 'Unspecified' },
  { value: 'parent1', label: 'Parent 1 side' },
  { value: 'parent2', label: 'Parent 2 side' },
];

export const PREVIOUS_CHILD_STATUS_OPTIONS: ReadonlyArray<{
  value: PreviousChildStatus;
  label: string;
}> = [
  { value: 'unknown', label: 'Unknown' },
  { value: 'affected', label: 'Affected' },
  { value: 'unaffected', label: 'Unaffected' },
  { value: 'carrier', label: 'Carrier' },
];

export const PREVIOUS_CHILD_OUTCOME_OPTIONS: ReadonlyArray<{
  value: PreviousChildOutcome;
  label: string;
}> = [
  { value: 'unknown', label: 'Unknown' },
  { value: 'live_birth', label: 'Live birth' },
  { value: 'stillbirth', label: 'Stillbirth' },
  { value: 'miscarriage', label: 'Miscarriage' },
  { value: 'termination', label: 'Termination' },
];

export const CONFIRMED_OPTIONS: ReadonlyArray<{
  value: 'unknown' | 'yes' | 'no';
  label: string;
}> = [
  { value: 'unknown', label: 'Unknown / not reported' },
  { value: 'yes', label: 'Yes' },
  { value: 'no', label: 'No' },
];

export const FINDING_TYPE_LABELS: Record<FindingType, string> = {
  shared_variant: 'Shared parental variant',
  parent_only: 'Variant in one parent only',
  same_gene_different_variant: 'Same gene, different variants',
  uncertain_variant: 'Uncertain variant',
  unassigned_variant: 'Unassigned variant',
};

export const ELIGIBILITY_LABELS: Record<FindingEligibility, string> = {
  eligible: 'Eligible',
  not_calculable: 'Not calculable',
  excluded: 'Excluded',
  pending_evaluation: 'Pending',
};

export const ELIGIBILITY_CHIP_CLASSES: Record<FindingEligibility, string> = {
  eligible: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  not_calculable: 'bg-amber-50 text-amber-900 border-amber-300',
  excluded: 'bg-slate-100 text-slate-800 border-slate-300',
  pending_evaluation: 'bg-sky-50 text-sky-900 border-sky-300',
};

export const ELIGIBILITY_SUGGESTIONS: Record<EligibilityReason, string> = {
  calculated:
    'No additional evidence is requested for this calculation; interpret it with a clinical geneticist.',
  calculated_transmission_only:
    'Clinical affected probability was not calculated; clinical correlation is needed.',
  uncertain_classification:
    'Review the variant classification or reclassify it with additional evidence.',
  no_gene_assigned:
    'Provide a gene annotation for the variant so it can be assigned to a finding.',
  inheritance_unknown:
    'Provide the inheritance pattern for the associated gene or condition.',
  parent_genotype_unknown:
    'Confirm the parental genotype, including parental sex where relevant.',
  other_parent_status_unknown:
    "Provide the other parent's genotype or an explicit tested-negative result.",
  other_parent_uncertain_variant:
    "Resolve the classification of the other parent's uncertain variant.",
  pending_compound_het_evaluation:
    'Complete the compound-heterozygous evaluation for this gene.',
  engine_not_calculable:
    'Review the inheritance model and parental genotypes with a clinical geneticist.',
  compound_het_condition_mismatch:
    'Confirm that both variants are associated with the same condition.',
  compound_het_evidence_missing:
    'Provide gene, classification, or inheritance evidence for both variants.',
  phase_unresolved:
    'Phase the variants to determine whether they are in trans.',
};

export const SCENARIO_LABELS: Record<BayesianScenario, string> = {
  population_prior: 'Population carrier prior',
  residual_after_negative_test: 'Residual risk after a negative test',
  relationship_prior: 'Relationship-based prior',
};

export const FINDING_VARIANT_CLASSIFICATION_LABELS: Record<
  VariantClassification,
  string
> = {
  pathogenic: 'Pathogenic',
  likely_pathogenic: 'Likely pathogenic',
  vus: 'Variant of uncertain significance (VUS)',
  likely_benign: 'Likely benign',
  benign: 'Benign',
  unknown: 'Unknown',
};

export const ZYGOSITY_LABELS: Record<Zygosity, string> = {
  homozygous: 'Homozygous',
  heterozygous: 'Heterozygous',
  hemizygous: 'Hemizygous',
  unknown: 'Unknown',
};

export const PARENT_LABELS: Record<'parent1' | 'parent2', string> = {
  parent1: 'Parent 1',
  parent2: 'Parent 2',
};

export const SKIP_REASON_LABELS: Record<string, string> = {
  malformed_line: 'Malformed line',
  invalid_position: 'Invalid position',
  invalid_chromosome: 'Invalid chromosome',
  invalid_allele: 'Invalid allele',
  symbolic_allele: 'Symbolic allele',
  ref_equals_alt: 'Reference equals alternate',
  no_genotype_field: 'No genotype field',
  no_call: 'No-call genotype',
  partial_no_call: 'Partial no-call genotype',
  unsupported_ploidy: 'Unsupported ploidy',
  filter_failed: 'Failed filter',
  low_depth: 'Below minimum depth',
  low_genotype_quality: 'Below minimum genotype quality',
  duplicate_record: 'Duplicate record',
};

