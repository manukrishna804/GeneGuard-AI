import type {
  EligibilityReason,
  OffspringRiskAssessmentResponse,
} from '../../types/consanguinity';
import {
  ELIGIBILITY_CHIP_CLASSES,
  ELIGIBILITY_LABELS,
  ELIGIBILITY_SUGGESTIONS,
  FINDING_TYPE_LABELS,
} from './constants';
import { formatLabel } from './format';
import { BulletList, StatusChip } from './ui';

function suggestionForReason(code: string | undefined): string | null {
  if (!code) {
    return null;
  }
  if (Object.prototype.hasOwnProperty.call(ELIGIBILITY_SUGGESTIONS, code)) {
    return ELIGIBILITY_SUGGESTIONS[code as EligibilityReason] ?? null;
  }
  return null;
}

export default function NotCalculatedTable({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const findings = result.findings ?? [];
  const rows = findings.filter(
    (finding) =>
      finding.eligibility !== 'eligible' &&
      finding.finding_type !== 'same_gene_different_variant' &&
      finding.finding_type !== 'uncertain_variant',
  );

  if (rows.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby="not-calculated-heading">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-gray-200 pb-2">
        <h3
          id="not-calculated-heading"
          className="text-xl font-semibold text-gray-900"
        >
          Not calculated
        </h3>
        <p className="text-sm text-gray-600">
          {rows.length} finding{rows.length === 1 ? '' : 's'} without a
          calculated risk
        </p>
      </div>

      <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
          <caption className="sr-only">
            Findings that were not calculated, with status, reason, missing
            evidence, and optional suggestions for known reason codes
          </caption>
          <thead className="bg-gray-50 text-xs uppercase tracking-wider text-gray-700">
            <tr>
              <th scope="col" className="px-4 py-3 font-semibold">
                Gene
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Condition / finding
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Status
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Reason
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Missing evidence
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                What would help (for known reason codes)
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200 align-top">
            {rows.map((finding) => {
              const suggestion = suggestionForReason(finding.reason_code);
              return (
                <tr key={finding.finding_id}>
                  <th
                    scope="row"
                    className="whitespace-nowrap px-4 py-3 font-mono text-xs font-semibold text-gray-900"
                  >
                    {finding.gene || 'not assigned'}
                  </th>
                  <td className="px-4 py-3">
                    <p className="font-medium text-gray-900">
                      {finding.condition || 'not reported'}
                    </p>
                    <p className="mt-0.5 text-xs text-gray-600">
                      {FINDING_TYPE_LABELS[finding.finding_type] ??
                        formatLabel(finding.finding_type)}
                    </p>
                    <p className="mt-1 font-mono text-[11px] text-gray-500">
                      {finding.finding_id}
                    </p>
                  </td>
                  <td className="px-4 py-3">
                    <StatusChip
                      className={
                        ELIGIBILITY_CHIP_CLASSES[finding.eligibility]
                      }
                    >
                      {ELIGIBILITY_LABELS[finding.eligibility] ??
                        formatLabel(finding.eligibility)}
                    </StatusChip>
                  </td>
                  <td className="px-4 py-3">
                    <p className="break-words text-gray-900">
                      {finding.reason || 'not reported'}
                    </p>
                    <p className="mt-1 font-mono text-[11px] text-gray-500">
                      {finding.reason_code}
                    </p>
                  </td>
                  <td className="min-w-52 px-4 py-3">
                    {(finding.missing_evidence ?? []).length > 0 ? (
                      <BulletList
                        items={finding.missing_evidence}
                        className="text-xs text-gray-800"
                      />
                    ) : (
                      <p className="text-xs text-gray-500">None reported.</p>
                    )}
                  </td>
                  <td className="min-w-56 px-4 py-3 text-xs text-gray-800">
                    {suggestion ?? (
                      <span className="text-gray-500">
                        No suggestion available for this reason code.
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
