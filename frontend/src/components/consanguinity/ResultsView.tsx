import type { OffspringRiskAssessmentResponse } from '../../types/consanguinity';
import CalculatedResults from './CalculatedResults';
import CompoundHetSection from './CompoundHetSection';
import ContextPanels from './ContextPanels';
import DataQualitySection from './DataQualitySection';
import InterventionsSection from './InterventionsSection';
import ModelEstimatesPanel from './ModelEstimatesPanel';
import NotCalculatedTable from './NotCalculatedTable';
import ReportActions from './ReportActions';
import UncertainVariantsSection from './UncertainVariantsSection';
import { BulletList, Icon } from './ui';

function SummaryTile({
  label,
  value,
  hint,
}: {
  label: string;
  value: string | number;
  hint?: string;
}) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <dt className="text-xs font-semibold uppercase tracking-wide text-gray-600">
        {label}
      </dt>
      <dd className="mt-1 text-2xl font-bold text-gray-900">{value}</dd>
      {hint && <dd className="mt-0.5 text-xs text-gray-600">{hint}</dd>}
    </div>
  );
}

export default function ResultsView({
  result,
  token,
  llmEnabled,
}: {
  result: OffspringRiskAssessmentResponse;
  token?: string | null;
  llmEnabled: boolean;
}) {
  const findings = result.findings ?? [];
  const risks = result.risks ?? [];
  const limitations = result.limitations ?? [];
  const noFindings = findings.length === 0 && risks.length === 0;

  const eligibleCount = findings.filter(
    (finding) => finding.eligibility === 'eligible',
  ).length;
  const notEligibleCount = findings.length - eligibleCount;
  const estimatedCount = (result.estimated_risks ?? []).length;
  const sharedRiskCount = result.shared_risk_count ?? 0;
  const uncertainVariantCount = result.uncertain_variant_count ?? 0;
  const compoundCandidatesCount = (
    result.compound_heterozygous_candidates ?? []
  ).length;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-2xl font-bold text-gray-900">
            <Icon name="verified" className="text-primary" />
            Assessment results
          </h2>
          <p className="mt-1 text-sm text-gray-600">
            Status: {result.status || 'not reported'}
            {result.assessment_id
              ? ` · Assessment ID: ${result.assessment_id}`
              : ''}
          </p>
        </div>
      </div>

      {/* (a) Always-visible disclaimer */}
      <div
        role="note"
        aria-label="Research and decision-support disclaimer"
        className="rounded-xl border-2 border-amber-400 bg-amber-50 p-5 text-amber-950"
      >
        <div className="flex items-start gap-3">
          <Icon name="gavel" className="text-2xl text-amber-800" />
          <div className="space-y-1 text-sm">
            <p className="text-base font-semibold">
              Research and decision-support use only — not a diagnosis
            </p>
            <p>
              This assessment is not a diagnostic test and does not provide a
              diagnosis, treatment plan, reproductive directive, or
              reassurance. It does not replace review by a clinical geneticist
              or genetic counsellor. Confirmatory testing and clinical
              correlation are required.
            </p>
          </div>
        </div>
      </div>

      {/* (b) Summary counts */}
      <section aria-labelledby="summary-counts-heading">
        <h3
          id="summary-counts-heading"
          className="mb-3 text-xl font-semibold text-gray-900"
        >
          Summary counts
        </h3>
        <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <SummaryTile
            label="Eligible findings"
            value={eligibleCount}
            hint="Findings eligible for calculation"
          />
          <SummaryTile
            label="Not eligible"
            value={notEligibleCount}
            hint="Findings not calculated"
          />
          <SummaryTile
            label="Shared risk count"
            value={sharedRiskCount}
            hint="Reported by the backend"
          />
          <SummaryTile
            label="Uncertain variants"
            value={uncertainVariantCount}
            hint="Reported by the backend"
          />
          <SummaryTile
            label="Compound-het candidates"
            value={compoundCandidatesCount}
            hint="Reported candidate entries"
          />
          <SummaryTile
            label="Model-based estimates"
            value={estimatedCount}
            hint="Separate from calculated findings"
          />
        </dl>
      </section>

      {noFindings && (
        <section
          aria-labelledby="empty-results-heading"
          className="rounded-xl border border-sky-300 bg-sky-50 p-5 text-sky-950"
        >
          <h3
            id="empty-results-heading"
            className="flex items-center gap-2 text-lg font-semibold"
          >
            <Icon name="info" />
            No findings returned
          </h3>
          <p className="mt-2 text-sm">
            This assessment returned no findings. Having no eligible findings
            does not mean there is no genetic risk: variants may be absent from
            the uploaded VCFs, unclassified, filtered out, or not captured by
            the annotation source.
          </p>
          <div className="mt-3">
            <h4 className="text-sm font-semibold">Limitations</h4>
            {limitations.length > 0 ? (
              <BulletList items={limitations} className="mt-1" />
            ) : (
              <p className="mt-1 text-sm">
                No limitations were returned in this response.
              </p>
            )}
          </div>
        </section>
      )}

      {/* (c) Calculated result cards */}
      <CalculatedResults result={result} />

      {/* (d) Not calculated table */}
      <NotCalculatedTable result={result} />

      {/* (e) Compound-heterozygous pairs */}
      <CompoundHetSection result={result} />

      {/* (f) Uncertain variants / VUS */}
      <UncertainVariantsSection result={result} />

      {/* (g) Model-based estimates panel */}
      <ModelEstimatesPanel result={result} />

      {/* (h) Context panels */}
      <section aria-labelledby="context-panels-heading" className="space-y-4">
        <div className="border-b border-gray-200 pb-2">
          <h3
            id="context-panels-heading"
            className="flex items-center gap-2 text-xl font-semibold text-gray-900"
          >
            <Icon name="hub" className="text-primary" />
            Context panels
          </h3>
          <p className="mt-1 text-sm text-gray-600">
            Family history, reported relationship context, and per-parent ROH
            summaries. These are context only and do not alter calculated
            offspring probabilities.
          </p>
        </div>
        <ContextPanels result={result} />
      </section>

      {/* (i) Data quality */}
      <DataQualitySection result={result} />

      {/* (j) Interventions */}
      <InterventionsSection result={result} />

      {/* (k) Limitations */}
      <section aria-labelledby="limitations-heading">
        <div className="mb-3 border-b border-gray-200 pb-2">
          <h3
            id="limitations-heading"
            className="text-xl font-semibold text-gray-900"
          >
            Limitations
          </h3>
        </div>
        {limitations.length > 0 ? (
          <BulletList
            items={limitations}
            className="rounded-xl border border-gray-200 bg-white p-5 text-gray-800 shadow-sm"
          />
        ) : (
          <p className="rounded-xl border border-gray-200 bg-white p-5 text-sm text-gray-500 shadow-sm">
            No limitations were returned in this response.
          </p>
        )}
      </section>

      <ReportActions result={result} token={token} llmEnabled={llmEnabled} />
    </div>
  );
}
