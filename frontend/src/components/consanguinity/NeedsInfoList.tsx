import type { RiskFinding } from '../../types/consanguinity';
import { needsInfoHelp } from './format';
export default function NeedsInfoList({
  findings,
}: {
  findings: RiskFinding[];
}) {
  if (findings.length === 0) {
    return null;
  }
  return (
    <section aria-labelledby="needs-info-heading">
      <h3
        id="needs-info-heading"
        className="mb-2 text-lg font-semibold text-gray-900"
      >
        Needs more information
      </h3>
      <ul className="divide-y divide-gray-200 rounded-lg border border-gray-200 bg-white">
        {findings.map((finding, index) => (
          <li
            key={`${finding.finding_id}-${index}`}
            className="px-4 py-3 text-sm"
          >
            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
              <span className="font-semibold text-gray-900">
                {finding.gene || 'Gene not assigned'}
              </span>
              {finding.condition && (
                <span className="text-xs text-gray-600">
                  {finding.condition}
                </span>
              )}
            </div>
            <p className="mt-1 break-words text-gray-800">
              {finding.reason || 'No reason was reported.'}
            </p>
            <p className="mt-1 break-words text-xs text-gray-700">
              <span className="font-semibold">What would help:</span>{' '}
              {needsInfoHelp(finding.reason_code)}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}
