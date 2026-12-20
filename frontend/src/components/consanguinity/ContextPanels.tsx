import type { OffspringRiskAssessmentResponse } from '../../types/consanguinity';
import { FamilyContextList } from './FindingParts';
import { formatLabel } from './format';
import RohPanel from './RohPanel';
import { BulletList, Icon } from './ui';

function rawValue(value: number | string | null | undefined): string {
  if (value === null || value === undefined) {
    return 'not reported';
  }
  return String(value);
}

export default function ContextPanels({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const findingsWithFamily = (result.findings ?? []).filter(
    (finding) => (finding.family_context ?? []).length > 0,
  );
  const familySummaries = result.family_history_context ?? [];
  const unmatched = result.unmatched_family_history ?? [];
  const consanguinity = result.consanguinity_summary;
  const legacyConsanguinity = result.consanguinity_context;

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="family-history-context-heading"
        className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
      >
        <h4
          id="family-history-context-heading"
          className="mb-1 flex items-center gap-2 text-lg font-semibold text-gray-900"
        >
          <Icon name="diversity_3" className="text-primary" />
          Family history context
        </h4>
        <p className="mb-4 text-sm text-gray-600">
          Reported family-history information and links to specific findings.
          Family context is descriptive and does not replace variant evidence.
        </p>

        {familySummaries.length > 0 && (
          <div className="mb-5">
            <h5 className="mb-1 text-sm font-semibold text-gray-900">
              Reported family-history summaries
            </h5>
            <BulletList items={familySummaries} />
          </div>
        )}

        <div className="mb-5">
          <h5 className="mb-2 text-sm font-semibold text-gray-900">
            Matched to findings ({findingsWithFamily.length})
          </h5>
          {findingsWithFamily.length > 0 ? (
            <div className="space-y-3">
              {findingsWithFamily.map((finding) => (
                <div
                  key={finding.finding_id}
                  className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-3"
                >
                  <p className="mb-2 text-sm font-semibold text-gray-900">
                    {finding.gene || 'Gene not reported'} ·{' '}
                    {finding.condition || 'Condition not reported'}
                    <span className="ml-2 font-mono text-[11px] font-normal text-gray-600">
                      {finding.finding_id}
                    </span>
                  </p>
                  <FamilyContextList items={finding.family_context} />
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-gray-500">
              No family-history entries were matched to findings.
            </p>
          )}
        </div>

        <div>
          <h5 className="mb-2 text-sm font-semibold text-gray-900">
            Unmatched entries ({unmatched.length})
          </h5>
          {unmatched.length > 0 ? (
            <FamilyContextList items={unmatched} />
          ) : (
            <p className="text-sm text-gray-500">
              No unmatched family-history entries were reported.
            </p>
          )}
        </div>
      </section>

      <section
        aria-labelledby="consanguinity-context-heading"
        className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
      >
        <h4
          id="consanguinity-context-heading"
          className="mb-1 flex items-center gap-2 text-lg font-semibold text-gray-900"
        >
          <Icon name="diversity_1" className="text-primary" />
          Consanguinity context
        </h4>
        <p className="mb-4 text-sm text-gray-600">
          Relationship-based context reported by the backend. Numeric values
          and text are shown as returned, with no conversion to risk.
        </p>

        {legacyConsanguinity && (
          <p className="mb-4 whitespace-pre-wrap break-words rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm text-gray-900">
            {legacyConsanguinity}
          </p>
        )}

        {consanguinity ? (
          <div className="space-y-4">
            <dl className="grid grid-cols-1 gap-3 text-sm md:grid-cols-2">
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                <dt className="text-xs font-medium text-gray-600">
                  Report relationship
                </dt>
                <dd className="mt-0.5 font-semibold text-gray-900">
                  {consanguinity.relationship || 'not reported'}
                </dd>
                <dd className="text-xs text-gray-600">
                  Label: {consanguinity.label || 'not reported'}
                </dd>
                <dd className="text-xs text-gray-600">
                  Basis: {consanguinity.basis || 'not reported'}
                  {consanguinity.basis
                    ? ` (${formatLabel(consanguinity.basis)})`
                    : ''}
                </dd>
              </div>
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                <dt className="text-xs font-medium text-gray-600">
                  Expected parental relatedness
                </dt>
                <dd className="mt-0.5 break-words font-semibold text-gray-900">
                  {consanguinity.expected_parental_relatedness_text ||
                    'not reported'}
                </dd>
                <dd className="text-xs text-gray-600">
                  Reported value:{' '}
                  {rawValue(consanguinity.expected_parental_relatedness)}
                </dd>
              </div>
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 md:col-span-2">
                <dt className="text-xs font-medium text-gray-600">
                  Expected offspring inbreeding coefficient
                </dt>
                <dd className="mt-0.5 break-words font-semibold text-gray-900">
                  {consanguinity.expected_offspring_inbreeding_coefficient_text ||
                    'not reported'}
                </dd>
                <dd className="text-xs text-gray-600">
                  Reported value:{' '}
                  {rawValue(
                    consanguinity.expected_offspring_inbreeding_coefficient,
                  )}
                </dd>
              </div>
            </dl>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div>
                <h5 className="mb-1 text-sm font-semibold text-gray-900">
                  Interpretation
                </h5>
                <BulletList items={consanguinity.interpretation} />
              </div>
              <div>
                <h5 className="mb-1 text-sm font-semibold text-gray-900">
                  Caveats
                </h5>
                <BulletList items={consanguinity.caveats} />
              </div>
            </div>
          </div>
        ) : (
          !legacyConsanguinity && (
            <p className="text-sm text-gray-500">
              No consanguinity summary was reported in this assessment.
            </p>
          )
        )}
      </section>

      <RohPanel result={result} />
    </div>
  );
}
