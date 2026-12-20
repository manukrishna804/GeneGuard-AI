import type { OffspringRiskAssessmentResponse } from '../../types/consanguinity';
import {
  ELIGIBILITY_CHIP_CLASSES,
  ELIGIBILITY_LABELS,
} from './constants';
import { formatLabel, formatProbability } from './format';
import { VariantList } from './FindingParts';
import { BulletList, Collapsible, StatusChip } from './ui';

export default function CompoundHetSection({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const findings = (result.findings ?? []).filter(
    (finding) => finding.finding_type === 'same_gene_different_variant',
  );
  const candidates = result.compound_heterozygous_candidates ?? [];

  if (findings.length === 0 && candidates.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby="compound-het-heading">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-gray-200 pb-2">
        <h3
          id="compound-het-heading"
          className="text-xl font-semibold text-gray-900"
        >
          Compound-heterozygous pairs
        </h3>
        <p className="text-sm text-gray-600">
          Same-gene, different-variant pairs including pending and unresolved
          evaluations
        </p>
      </div>

      {findings.length > 0 ? (
        <div className="space-y-4">
          {findings.map((finding) => {
            const p1 = finding.parent1_variants ?? [];
            const p2 = finding.parent2_variants ?? [];
            return (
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

                <dl className="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <dt className="text-xs font-medium text-gray-600">
                      Inheritance
                    </dt>
                    <dd className="font-semibold">
                      {formatLabel(finding.inheritance)}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <dt className="text-xs font-medium text-gray-600">
                      Parent 1 status
                    </dt>
                    <dd className="font-semibold">
                      {finding.parent1_status || 'not reported'}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <dt className="text-xs font-medium text-gray-600">
                      Parent 2 status
                    </dt>
                    <dd className="font-semibold">
                      {finding.parent2_status || 'not reported'}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <dt className="text-xs font-medium text-gray-600">
                      Reason code
                    </dt>
                    <dd className="break-all font-mono text-xs">
                      {finding.reason_code}
                    </dd>
                  </div>
                </dl>

                <div className="mt-3 rounded-lg border border-gray-200 bg-gray-50 p-3">
                  <p className="text-sm text-gray-900">
                    {finding.reason || 'No reason was reported.'}
                  </p>
                </div>

                {finding.calculation && (
                  <dl className="mt-3 grid grid-cols-1 gap-2 text-sm sm:grid-cols-4">
                    <div>
                      <dt className="text-xs text-gray-600">Affected</dt>
                      <dd className="font-semibold">
                        {formatProbability(
                          finding.calculation.affected_probability,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs text-gray-600">Carrier</dt>
                      <dd className="font-semibold">
                        {formatProbability(
                          finding.calculation.carrier_probability,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs text-gray-600">Unaffected</dt>
                      <dd className="font-semibold">
                        {formatProbability(
                          finding.calculation.unaffected_probability,
                        )}
                      </dd>
                    </div>
                    {finding.calculation.clinical_affected_probability !==
                      null &&
                      finding.calculation.clinical_affected_probability !==
                        undefined && (
                        <div>
                          <dt className="text-xs text-gray-600">
                            Clinical affected
                          </dt>
                          <dd className="font-semibold">
                            {formatProbability(
                              finding.calculation
                                .clinical_affected_probability,
                            )}
                          </dd>
                        </div>
                      )}
                  </dl>
                )}

                <div className="mt-4">
                  <h5 className="mb-1 text-sm font-semibold text-gray-900">
                    Missing evidence
                  </h5>
                  <BulletList
                    items={finding.missing_evidence}
                    emptyText="No missing evidence reported."
                  />
                </div>

                <div className="mt-4">
                  <Collapsible
                    title="Pair variants, caveats, and note context"
                    summary={`${p1.length + p2.length} variants`}
                  >
                    <div className="space-y-4">
                      <VariantList
                        title="Parent 1 variants"
                        variants={p1}
                      />
                      <VariantList
                        title="Parent 2 variants"
                        variants={p2}
                      />
                      <div>
                        <h6 className="mb-1 text-xs font-semibold text-gray-700">
                          Caveats
                        </h6>
                        <BulletList items={finding.caveats} />
                      </div>
                      <div>
                        <h6 className="mb-1 text-xs font-semibold text-gray-700">
                          Consanguinity notes
                        </h6>
                        <BulletList items={finding.consanguinity_context} />
                      </div>
                      <div>
                        <h6 className="mb-1 text-xs font-semibold text-gray-700">
                          ROH notes
                        </h6>
                        <BulletList items={finding.roh_context} />
                      </div>
                    </div>
                  </Collapsible>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
          <p className="mb-2 text-sm text-gray-700">
            The response also reports these compound-heterozygous candidates:
          </p>
          <BulletList items={candidates} />
        </div>
      )}

      {findings.length > 0 && candidates.length > 0 && (
        <div className="mt-4 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
          <h4 className="mb-2 text-sm font-semibold text-gray-900">
            Additional compound-heterozygous candidate labels from the response
          </h4>
          <BulletList items={candidates} />
        </div>
      )}
    </section>
  );
}
