import type {
  OffspringRiskAssessmentResponse,
  OffspringRiskResult,
} from '../../types/consanguinity';
import FindingCard from './FindingCard';
import { BulletList } from './ui';
import { formatLabel, formatProbability } from './format';

function LegacyRiskCard({ risk }: { risk: OffspringRiskResult }) {
  return (
    <article className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center gap-2">
        {risk.gene && (
          <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-xs font-bold text-blue-900">
            {risk.gene}
          </span>
        )}
        <span className="rounded-full border border-emerald-300 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
          Eligible
        </span>
      </div>
      <h4 className="mt-2 break-words text-lg font-semibold text-gray-900">
        {risk.condition || 'Condition not reported'}
      </h4>
      <dl className="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">Inheritance</dt>
          <dd className="font-semibold">{formatLabel(risk.inheritance)}</dd>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Parent 1 status
          </dt>
          <dd className="font-semibold">
            {risk.parent1_status || 'not reported'}
          </dd>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Parent 2 status
          </dt>
          <dd className="font-semibold">
            {risk.parent2_status || 'not reported'}
          </dd>
        </div>
      </dl>
      <dl className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-red-950">
          <dt className="text-xs font-medium">Affected</dt>
          <dd className="text-xl font-bold">
            {formatProbability(risk.affected_probability)}
          </dd>
        </div>
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-950">
          <dt className="text-xs font-medium">Carrier</dt>
          <dd className="text-xl font-bold">
            {formatProbability(risk.carrier_probability)}
          </dd>
        </div>
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-950">
          <dt className="text-xs font-medium">Unaffected</dt>
          <dd className="text-xl font-bold">
            {formatProbability(risk.unaffected_probability)}
          </dd>
        </div>
      </dl>
      {risk.explanation && (
        <p className="mt-4 whitespace-pre-wrap break-words text-sm text-gray-800">
          {risk.explanation}
        </p>
      )}
      {(risk.evidence_sources ?? []).length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-semibold text-gray-700">
            Evidence sources
          </p>
          <BulletList items={risk.evidence_sources} />
        </div>
      )}
    </article>
  );
}

export default function CalculatedResults({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const findings = result.findings ?? [];
  const eligibleFindings = findings.filter(
    (finding) => finding.eligibility === 'eligible',
  );
  const findingIds = new Set(findings.map((finding) => finding.finding_id));
  const legacyRisks =
    findings.length === 0
      ? result.risks ?? []
      : (result.risks ?? []).filter(
          (risk) =>
            Boolean(risk.finding_id) &&
            !findingIds.has(risk.finding_id as string),
        );

  if (eligibleFindings.length === 0 && legacyRisks.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby="calculated-results-heading">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-gray-200 pb-2">
        <h3
          id="calculated-results-heading"
          className="text-xl font-semibold text-gray-900"
        >
          Calculated findings
        </h3>
        <p className="text-sm text-gray-600">
          {eligibleFindings.length + legacyRisks.length} eligible finding
          {eligibleFindings.length + legacyRisks.length === 1 ? '' : 's'}
        </p>
      </div>
      <div className="space-y-4">
        {eligibleFindings.map((finding) => (
          <FindingCard key={finding.finding_id} finding={finding} />
        ))}
        {legacyRisks.map((risk, index) => (
          <LegacyRiskCard
            key={risk.finding_id ?? `legacy-risk-${index}`}
            risk={risk}
          />
        ))}
      </div>
    </section>
  );
}
