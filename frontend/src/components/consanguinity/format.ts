import type {
  BayesianScenario,
  ConsanguinityType,
  EligibilityReason,
  FindingType,
  FindingVariant,
  InterventionRecommendation,
  OffspringRiskAssessmentResponse,
  ParentId,
  ParentSex,
  RiskFinding,
  VariantClassification,
  Zygosity,
} from '../../types/consanguinity';

/** Format a backend probability for display without recomputing it. */
export function formatProbability(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'not calculated';
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return 'not calculated';
  if (numeric === 0) return '0%';
  const percentage = numeric * 100;
  if (numeric > 0 && percentage < 0.01) return '<0.01%';
  let formatted = percentage.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
  if (!formatted || formatted === '-0') formatted = '0';
  return `${formatted}%`;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '0';
  return value.toLocaleString('en-US');
}

export function formatBp(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'not reported';
  return `${value.toLocaleString('en-US')} bp`;
}

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return 'unknown size';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function dedupeStrings(
  items: Array<string | null | undefined> | null | undefined,
): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const item of items ?? []) {
    const trimmed = item?.trim();
    if (!trimmed || seen.has(trimmed)) continue;
    seen.add(trimmed);
    result.push(trimmed);
  }
  return result;
}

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
  { value: 'unknown', label: 'Not reported' },
  { value: 'female', label: 'Female' },
  { value: 'male', label: 'Male' },
];

export const CONFIRMED_OPTIONS: ReadonlyArray<{
  value: 'unknown' | 'yes' | 'no';
  label: string;
}> = [
  { value: 'unknown', label: 'Unknown / not reported' },
  { value: 'yes', label: 'Yes' },
  { value: 'no', label: 'No' },
];

export const SCENARIO_LABELS: Record<BayesianScenario, string> = {
  population_prior: 'Population carrier prior',
  residual_after_negative_test: 'Residual risk after a negative test',
  relationship_prior: 'Relationship-based prior',
};

const ENUM_LABELS: Record<string, string> = {
  autosomal_recessive: 'Autosomal recessive',
  autosomal_dominant: 'Autosomal dominant',
  x_linked_recessive: 'X-linked recessive',
  x_linked_dominant: 'X-linked dominant',
  mitochondrial: 'Mitochondrial',
  shared_variant: 'Shared parental variant',
  parent_only: 'Variant in one parent only',
  same_gene_different_variant: 'Compound heterozygous pair',
  uncertain_variant: 'Uncertain variant',
  unassigned_variant: 'Unassigned variant',
  pathogenic: 'Pathogenic',
  likely_pathogenic: 'Likely pathogenic',
  vus: 'Variant of uncertain significance',
  likely_benign: 'Likely benign',
  benign: 'Benign',
  unknown: 'Unknown',
  homozygous: 'Homozygous',
  heterozygous: 'Heterozygous',
  hemizygous: 'Hemizygous',
  eligible: 'Eligible',
  not_calculable: 'Not calculable',
  excluded: 'Excluded',
  pending_evaluation: 'Pending evaluation',
  calculated: 'Calculated',
  calculated_transmission_only: 'Calculated (transmission only)',
  uncertain_classification: 'Uncertain classification',
  no_gene_assigned: 'No gene assigned',
  inheritance_unknown: 'Inheritance unknown',
  parent_genotype_unknown: 'Parent genotype unknown',
  other_parent_status_unknown: 'Other parent status unknown',
  other_parent_uncertain_variant: "Other parent's variant uncertain",
  pending_compound_het_evaluation: 'Pending compound-heterozygous evaluation',
  engine_not_calculable: 'Not calculable',
  compound_het_condition_mismatch: 'Compound heterozygous condition mismatch',
  compound_het_evidence_missing: 'Compound heterozygous evidence missing',
  phase_unresolved: 'Phase unresolved',
  unrelated: 'Unrelated',
  first_cousin: 'First cousins',
  second_cousin: 'Second cousins',
  third_cousin: 'Third cousins',
  first_cousin_once_removed: 'First cousins once removed',
  second_cousin_once_removed: 'Second cousins once removed',
  double_first_cousin: 'Double first cousins',
  half_sibling: 'Half-siblings',
  uncle_niece: 'Uncle/niece or aunt/nephew',
  other: 'Other',
  tested_negative: 'Tested negative (reference)',
  not_detected: 'Not detected (not established)',
  uncertain_variant_only: 'Only an uncertain variant detected',
  has_qualifying_variant: 'Has qualifying variant',
  unaffected: 'Unaffected (reference)',
  carrier: 'Carrier',
  affected: 'Affected',
  variant_present: 'Variant present',
  none: 'None',
  offline_index: 'Offline index',
  live_clinvar: 'Live ClinVar',
  relationship_expectation: 'Relationship expectation',
  user_supplied: 'User supplied',
};

function hasEnumLabel(value: string): boolean {
  return (
    Object.prototype.hasOwnProperty.call(ENUM_LABELS, value) ||
    Object.prototype.hasOwnProperty.call(ENUM_LABELS, value.toLowerCase())
  );
}

function inlineCase(label: string): string {
  if (/^X-linked\b/.test(label)) return label;
  return label.charAt(0).toLowerCase() + label.slice(1);
}

/** One shared formatter for raw backend enum values and tokens. */
export function formatEnumLabel(
  value: string | null | undefined,
  options: { inline?: boolean } = {},
): string {
  const raw = value?.trim() ?? '';
  if (!raw) return '';
  const mapped = hasEnumLabel(raw)
    ? ENUM_LABELS[raw] ?? ENUM_LABELS[raw.toLowerCase()]
    : raw.replaceAll('_', ' ');
  return options.inline ? inlineCase(mapped) : mapped;
}

/** Replace known raw enum tokens inside backend sentences with readable labels. */
export function formatBackendText(text: string | null | undefined): string {
  if (!text) return '';
  return text.replace(/\b(?:[a-z][a-z0-9]*(?:_[a-z0-9]+)+|vus)\b/g, (token) =>
    hasEnumLabel(token) ? formatEnumLabel(token, { inline: true }) : token,
  );
}

export const DATA_SOURCES_ATTRIBUTION_PREFIX =
  'Variant classifications and review status: ClinVar (NCBI), https://www.ncbi.nlm.nih.gov/clinvar/. Disease and inheritance information: Orphadata, Orphanet (INSERM), licensed CC BY 4.0, https://www.orphadata.com.';

export const DATA_SOURCES_VERIFICATION_SENTENCE =
  'Classifications change over time; verify against the current database before clinical use.';

export function formatIndexedAtDate(
  value: string | null | undefined,
): string | null {
  const raw = value?.trim() ?? '';
  if (!raw) return null;
  const match = raw.match(/^(\d{4}-\d{2}-\d{2})/);
  return match ? match[1] : null;
}

/** Build the fixed data-sources attribution shown in the Method panel. */
export function buildDataSourcesAttribution(
  indexedAt?: string | null,
): string {
  const date = formatIndexedAtDate(indexedAt);
  const indexSentence = date
    ? `Data are taken from a local index built on ${date}.`
    : 'Data are taken from a local index.';
  return `${DATA_SOURCES_ATTRIBUTION_PREFIX} ${indexSentence} ${DATA_SOURCES_VERIFICATION_SENTENCE}`;
}

export function findingTypeLabel(type: FindingType): string {
  return hasEnumLabel(type) ? formatEnumLabel(type) : 'Finding';
}

export function formatClassification(value: VariantClassification | null | undefined): string {
  if (!value || value === 'unknown') return 'Unclassified';
  return formatEnumLabel(value);
}

export function formatZygosity(value: Zygosity | null | undefined): string {
  if (!value || value === 'unknown') return 'Unknown';
  return formatEnumLabel(value);
}

export function formatInheritance(value: string | null | undefined): string {
  if (!value) return 'Not reported';
  const normalized = value.trim();
  if (!normalized) return 'Not reported';
  return formatEnumLabel(normalized);
}

export function formatInheritanceSource(value: string | null | undefined): string {
  const normalized = value?.trim().toLowerCase() ?? '';
  if (!normalized) return 'source not reported';
  if (normalized === 'variant annotation') return 'from variant annotation';
  if (normalized.includes('condition mapping')) {
    return 'development mapping, not authoritative';
  }
  return value?.trim() ?? 'source not reported';
}

export interface ConfirmableNegative {
  findingId: string;
  gene: string;
  parent: ParentId;
}

export function getConfirmableNegative(
  finding: RiskFinding,
): ConfirmableNegative | null {
  if (finding.reason_code !== 'other_parent_status_unknown') return null;
  const gene = (finding.gene ?? '').trim();
  if (!gene) return null;
  const status1 = (finding.parent1_status ?? '').trim().toLowerCase();
  const status2 = (finding.parent2_status ?? '').trim().toLowerCase();
  const isVariantBearing = (status: string) =>
    status === 'carrier' ||
    status.startsWith('carrier of ') ||
    status === 'affected' ||
    status === 'variant present';
  if (status2 === 'not_detected' && isVariantBearing(status1)) {
    return { findingId: finding.finding_id, gene, parent: 'parent2' };
  }
  if (status1 === 'not_detected' && isVariantBearing(status2)) {
    return { findingId: finding.finding_id, gene, parent: 'parent1' };
  }
  return null;
}

export function isCarrierStatus(status: string | null | undefined): boolean {
  const normalized = (status ?? '').trim().toLowerCase();
  return normalized === 'carrier' || normalized.startsWith('carrier of ');
}

export function parentGenotypeWords(status: string | null | undefined): string {
  const normalized = (status ?? '').trim().toLowerCase();
  if (!normalized || normalized === 'unknown') return 'unknown';
  if (normalized.startsWith('carrier of ')) return normalized;
  return formatEnumLabel(normalized, { inline: true });
}

export const PARENT_LABELS: Record<ParentId, string> = {
  parent1: 'Parent 1',
  parent2: 'Parent 2',
};

/** Fixed help text for the reason codes defined by the backend schema. */
export const NEEDS_INFO_HELP: Record<EligibilityReason, string> = {
  calculated:
    'No further information is requested for this calculation; interpret it with a clinical geneticist.',
  calculated_transmission_only:
    'Clinical affected probability was not calculated; clinical correlation is needed.',
  uncertain_classification:
    'Review the variant classification or reclassify it with additional evidence.',
  no_gene_assigned:
    'Provide a gene annotation for the variant so it can be assigned to a finding.',
  inheritance_unknown: 'Provide the inheritance pattern for the associated gene or condition.',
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
  phase_unresolved: 'Phase the variants to determine whether they are in trans.',
};

export function needsInfoHelp(code: EligibilityReason | string | null): string {
  if (code && Object.prototype.hasOwnProperty.call(NEEDS_INFO_HELP, code)) {
    return NEEDS_INFO_HELP[code as EligibilityReason];
  }
  return 'Review this finding with a clinical geneticist.';
}

export function isCalculatedFinding(finding: RiskFinding): boolean {
  return finding.eligibility === 'eligible' && finding.calculation != null;
}

export function getCalculatedFindings(result: OffspringRiskAssessmentResponse): RiskFinding[] {
  return (result.findings ?? []).filter(isCalculatedFinding);
}

export function getNeedsInfoFindings(result: OffspringRiskAssessmentResponse): RiskFinding[] {
  return (result.findings ?? []).filter(
    (finding) => !isCalculatedFinding(finding) && finding.finding_type !== 'uncertain_variant',
  );
}

export function getUncertainFindings(result: OffspringRiskAssessmentResponse): RiskFinding[] {
  return (result.findings ?? []).filter((finding) => finding.finding_type === 'uncertain_variant');
}

export interface DiscussionPoint extends InterventionRecommendation {
  key: string;
}

export function getDiscussionPoints(result: OffspringRiskAssessmentResponse): DiscussionPoint[] {
  const seen = new Set<string>();
  const points: DiscussionPoint[] = [];
  for (const intervention of result.interventions ?? []) {
    for (const recommendation of intervention.recommendations ?? []) {
      const option = recommendation.option.trim();
      const reason = recommendation.reason.trim();
      if (!option && !reason) continue;
      const key = `${option.toLowerCase()}\u0000${reason.toLowerCase()}`;
      if (seen.has(key)) continue;
      seen.add(key);
      points.push({ option, reason, key });
    }
  }
  return points;
}

export function parseEvidenceOneLine(sources: string[] | null | undefined): string {
  const parts: string[] = [];
  const seen = new Set<string>();
  const add = (part: string) => {
    const cleaned = part.trim().replace(/[.;]+$/, '');
    if (!cleaned || seen.has(cleaned)) return;
    seen.add(cleaned);
    parts.push(cleaned);
  };
  for (const raw of sources ?? []) {
    const text = raw.trim();
    if (!text) continue;
    const review = text.match(/^ClinVar review status:\s*(.+)$/i);
    if (review) {
      add(`ClinVar review: ${review[1]}`);
      continue;
    }
    const evaluated = text.match(/^ClinVar last evaluated\s+(.+)$/i);
    if (evaluated) {
      add(`Last evaluated ${evaluated[1]}`);
      continue;
    }
    if (/^ClinVar variant_summary:/i.test(text)) continue;
    if (/^ClinVar VariationID\b/i.test(text)) continue;
    if (/^Orphadata inheritance\b/i.test(text)) {
      add('Orphadata inheritance');
      continue;
    }
    add(text);
  }
  return parts.join('; ');
}

function parseVariantCoordinate(value: string): string | null {
  const match = value
    .trim()
    .match(/^((?:chr)?[0-9A-Za-z]+)[:\s-](\d+)[:\s-]([ACGTN]+)[>:\s/-]([ACGTN]+)$/i);
  if (!match) return null;
  return `${match[1]}:${match[2]} ${match[3].toUpperCase()}>${match[4].toUpperCase()}`;
}

function isCoordinateLikeName(value: string): boolean {
  if (parseVariantCoordinate(value)) return true;
  return /^(?:chr)?[0-9A-Za-z_]+[:-]\d+/.test(value.trim());
}

function isHumanReadableVariantName(name: string, gene?: string | null): boolean {
  const trimmed = name.trim();
  if (!trimmed) return false;
  const normalizedGene = gene?.trim().toUpperCase();
  if (normalizedGene && trimmed.toUpperCase() === normalizedGene) return false;
  return !isCoordinateLikeName(trimmed);
}

export interface VariantDisplayInfo {
  primary: string;
  build: string | null;
}

export function variantDisplay(
  variant: FindingVariant,
  genomeBuild?: string | null,
): VariantDisplayInfo {
  const rawName = variant.variant_name?.trim() ?? '';
  if (rawName && isHumanReadableVariantName(rawName, variant.gene)) {
    return { primary: rawName, build: null };
  }
  const rawId = variant.variant_id?.trim() ?? '';
  const candidate = rawId || (isCoordinateLikeName(rawName) ? rawName : '');
  if (!candidate) {
    return { primary: rawName || 'Variant not reported', build: null };
  }
  const parsed = parseVariantCoordinate(candidate);
  if (parsed) {
    return { primary: parsed, build: genomeBuild?.trim() || null };
  }
  return { primary: candidate, build: null };
}

export function variantDisplayName(
  variant: FindingVariant,
  genomeBuild?: string | null,
): string {
  const display = variantDisplay(variant, genomeBuild);
  return display.build ? `${display.primary} (${display.build})` : display.primary;
}

export interface UniqueUncertainVariant {
  key: string;
  gene: string;
  variant: FindingVariant;
  parents: ParentId[];
}

export function getUniqueUncertainVariants(
  result: OffspringRiskAssessmentResponse,
): UniqueUncertainVariant[] {
  const byKey = new Map<string, UniqueUncertainVariant>();
  for (const finding of getUncertainFindings(result)) {
    const sources: Array<[ParentId, FindingVariant[] | undefined]> = [
      ['parent1', finding.parent1_variants],
      ['parent2', finding.parent2_variants],
    ];
    for (const [parent, variants] of sources) {
      for (const [variantIndex, variant] of (variants ?? []).entries()) {
        const gene = (variant.gene || finding.gene || '').trim() || 'Gene not reported';
        const idPart = (variant.variant_id || variant.variant_name || '').trim().toLowerCase();
        const key = `${gene.toLowerCase()}\u0000${
          idPart || `missing-${finding.finding_id}-${parent}-${variantIndex}`
        }`;
        let row = byKey.get(key);
        if (!row) {
          row = { key, gene, variant, parents: [] };
          byKey.set(key, row);
        }
        if (!row.parents.includes(parent)) row.parents.push(parent);
      }
    }
  }
  return Array.from(byKey.values());
}

export function getGenomeBuild(
  result: OffspringRiskAssessmentResponse,
  parents?: ParentId[],
): string | null {
  const summaries = result.parsing_summaries ?? [];
  const filtered =
    parents && parents.length > 0
      ? summaries.filter((summary) => parents.includes(summary.parent))
      : summaries;
  const builds = dedupeStrings(filtered.map((summary) => summary.genome_build));
  return builds.length === 1 ? builds[0] : null;
}
