import type {
  FindingVariant,
  OffspringRiskAssessmentResponse,
} from '../../types/consanguinity';
import {
  ELIGIBILITY_CHIP_CLASSES,
  ELIGIBILITY_LABELS,
  FINDING_VARIANT_CLASSIFICATION_LABELS,
  ZYGOSITY_LABELS,
} from './constants';
import { formatLabel } from './format';
import { VariantList } from './FindingParts';
import { BulletList, Collapsible, StatusChip } from './ui';

interface VusVariantRow {
  key: string;
  parent: 'Parent 1' | 'Parent 2';
  variant: FindingVariant;
}

export default function UncertainVariantsSection({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const findings = result.findings ?? [];
  const uncertainFindings = findings.filter(
    (finding) => finding.finding_type === 'uncertain_variant',
  );

  const vusRows: VusVariantRow[] = [];
  const seen = new Set<string>();
  for (const finding of findings) {
    const groups: Array<['Parent 1' | 'Parent 2', FindingVariant[]]> = [
      ['Parent 1', finding.parent1_variants ?? []],
      ['Parent 2', finding.parent2_variants ?? []],
    ];
    for (const [parent, variants] of groups) {
      for (const variant of variants) {
        if (variant.classification !== 'vus') {
          continue;
        }
        const key = `${parent}|${variant.variant_id ?? ''}|${
          variant.variant_name ?? ''
        }|${variant.gene ?? ''}`;
        if (seen.has(key)) {
          continue;
        }
        seen.add(key);
        vusRows.push({ key, parent, variant });
      }
    }
  }

  const uncertainCount = result.uncertain_variant_count ?? 0;
  if (
    uncertainFindings.length === 0 &&
    vusRows.length === 0 &&
    uncertainCount === 0
  ) {
    return null;
  }

  return (
    <section aria-labelledby="uncertain-variants-heading">
      <div className="mb-4 border-b border-gray-200 pb-2">
        <h3
          id="uncertain-variants-heading"
          className="text-xl font-semibold text-gray-900"
        >
          Uncertain variants and variants of uncertain significance (VUS)
        </h3>
      </div>

      <p
        role="note"
        className="mb-4 rounded-xl border border-slate-300 bg-slate-100 p-4 text-sm font-medium text-slate-900"
      >
        Exclusion statement: Variants of uncertain significance (VUS) and
        uncertain variants are excluded from definitive risk calculations.
        Their presence does not establish risk and requires review by a
        clinical geneticist.
      </p>

      {uncertainFindings.length === 0 && vusRows.length === 0 && (
        <p className="mb-4 rounded-xl border border-gray-200 bg-white p-4 text-sm text-gray-700 shadow-sm">
          The response reports an uncertain-variant count of {uncertainCount},
          but does not include per-variant detail in this response.
        </p>
      )}

      {uncertainFindings.length > 0 && (
        <div className="space-y-4">
          {uncertainFindings.map((finding) => (
            <article
              key={finding.finding_id}
              className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    {finding.gene && (
                      <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-xs font-bold text-blue-900">
                        {finding.gene}
                      </span>
                    )}
                    <StatusChip
                      className={
                        ELIGIBILITY_CHIP_CLASSES[finding.eligibility]
                      }
                    >
                      {ELIGIBILITY_LABELS[finding.eligibility] ??
                        formatLabel(finding.eligibility)}
                    </StatusChip>
                  </div>
                  <h4 className="break-words text-base font-semibold text-gray-900">
                    {finding.condition || 'Condition not reported'}
                  </h4>
                </div>
                <span className="text-xs text-gray-500">
                  {finding.finding_id}
                </span>
              </div>

              <p className="mt-3 text-sm text-gray-900">
                {finding.reason || 'No reason was reported.'}
              </p>

              <dl className="mt-3 grid grid-cols-1 gap-2 text-xs sm:grid-cols-3">
                <div className="rounded-md border border-gray-200 bg-gray-50 p-2">
                  <dt className="font-medium text-gray-600">Inheritance</dt>
                  <dd>{formatLabel(finding.inheritance)}</dd>
                </div>
                <div className="rounded-md border border-gray-200 bg-gray-50 p-2">
                  <dt className="font-medium text-gray-600">
                    Parent 1 status
                  </dt>
                  <dd>{finding.parent1_status || 'not reported'}</dd>
                </div>
                <div className="rounded-md border border-gray-200 bg-gray-50 p-2">
                  <dt className="font-medium text-gray-600">
                    Parent 2 status
                  </dt>
                  <dd>{finding.parent2_status || 'not reported'}</dd>
                </div>
              </dl>

              <div className="mt-3">
                <h5 className="mb-1 text-sm font-semibold text-gray-900">
                  Missing evidence
                </h5>
                <BulletList
                  items={finding.missing_evidence}
                  emptyText="No missing evidence reported."
                />
              </div>

              <div className="mt-4">
                <Collapsible title="Uncertain variant details">
                  <div className="space-y-4">
                    <VariantList
                      title="Parent 1 variants"
                      variants={finding.parent1_variants}
                    />
                    <VariantList
                      title="Parent 2 variants"
                      variants={finding.parent2_variants}
                    />
                    <div>
                      <h6 className="mb-1 text-xs font-semibold text-gray-700">
                        Caveats
                      </h6>
                      <BulletList items={finding.caveats} />
                    </div>
                  </div>
                </Collapsible>
              </div>
            </article>
          ))}
        </div>
      )}

      {vusRows.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
            <caption className="px-4 pt-4 text-left text-sm font-semibold text-gray-900">
              Variants classified as VUS in the response
            </caption>
            <thead className="bg-gray-50 text-xs uppercase tracking-wider text-gray-700">
              <tr>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Parent
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Gene
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Variant
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Classification
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Zygosity / genotype
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Condition / inheritance
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Evidence sources
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200 align-top">
              {vusRows.map(({ key, parent, variant }) => (
                <tr key={key}>
                  <th
                    scope="row"
                    className="whitespace-nowrap px-4 py-3 font-medium text-gray-900"
                  >
                    {parent}
                  </th>
                  <td className="px-4 py-3 font-mono text-xs">
                    {variant.gene || 'not reported'}
                  </td>
                  <td className="px-4 py-3">
                    <p className="font-medium text-gray-900">
                      {variant.variant_name || 'Variant name not reported'}
                    </p>
                    {variant.variant_id && (
                      <p className="break-all text-xs text-gray-600">
                        {variant.variant_id}
                      </p>
                    )}
                    {variant.original_representation && (
                      <p className="mt-1 break-all text-xs text-gray-600">
                        {variant.original_representation}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {FINDING_VARIANT_CLASSIFICATION_LABELS[
                      variant.classification ?? 'unknown'
                    ] ?? formatLabel(variant.classification)}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <p>
                      {ZYGOSITY_LABELS[variant.zygosity ?? 'unknown'] ??
                        formatLabel(variant.zygosity)}
                    </p>
                    {variant.genotype && (
                      <p className="text-gray-600">{variant.genotype}</p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <p>{variant.condition || 'not reported'}</p>
                    <p className="text-gray-600">
                      {variant.inheritance || 'inheritance not reported'}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    {(variant.evidence_sources ?? []).length > 0
                      ? (variant.evidence_sources ?? []).join(', ')
                      : 'None reported'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
