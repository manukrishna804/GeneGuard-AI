import type { PRSQC, PRSResult } from './prsTypes';

export function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function formatScore(value: unknown): string {
  return isFiniteNumber(value) ? String(value) : 'Not available';
}

export function formatPercent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

export function buildCoverageText(qc?: PRSQC | null): string | null {
  if (!qc) return null;

  const nScored = isFiniteNumber(qc.n_scored)
    ? qc.n_scored
    : qc.aligned_variants;
  const nTotal = isFiniteNumber(qc.n_total)
    ? qc.n_total
    : qc.total_model_variants;

  if (
    !isFiniteNumber(nScored) ||
    !isFiniteNumber(nTotal) ||
    !isFiniteNumber(qc.coverage) ||
    !isFiniteNumber(qc.weight_fraction)
  ) {
    return null;
  }

  return (
    `${nScored} of ${nTotal} model variants scored ` +
    `(${formatPercent(qc.coverage)}), covering ` +
    `${formatPercent(qc.weight_fraction)} of the model's total weight`
  );
}

export function statusLabel(status?: string | null): string {
  if (!status) return 'Unknown';
  return status
    .split('_')
    .filter(Boolean)
    .map(part => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
    .join(' ');
}

export interface ExclusionItem {
  label: string;
  value: string;
}

function countText(value: unknown): string {
  return isFiniteNumber(value) ? String(value) : 'Not available';
}

export function getExclusionItems(result: PRSResult): ExclusionItem[] {
  const scoredMulti = countText(result.scored_multiallelic);
  const excludedMulti = countText(result.excluded_multiallelic_ref_effect);

  return [
    { label: 'Ambiguous', value: countText(result.excluded_ambiguous) },
    { label: 'Missing genotype', value: countText(result.excluded_missing_gt) },
    { label: 'Unsupported', value: countText(result.excluded_unsupported) },
    { label: 'Non-autosomal', value: countText(result.excluded_non_autosomal) },
    { label: 'Invalid genotype', value: countText(result.excluded_invalid_gt) },
    {
      label: 'Multi-allelic',
      value: `scored ${scoredMulti}, excluded ${excludedMulti}`,
    },
  ];
}
