import type {
  OffspringRiskAssessmentResponse,
  RohSummaryModel,
} from '../../types/consanguinity';
import {
  formatBp,
  formatCount,
  formatLabel,
  formatRecordEntries,
} from './format';
import { KeyValueList } from './FindingParts';
import { BulletList, Collapsible, Icon } from './ui';

function RohSummaryCard({ summary }: { summary: RohSummaryModel }) {
  const parentLabel =
    summary.parent === 'parent1' ? 'Parent 1' : 'Parent 2';
  const runs = summary.runs ?? [];
  const candidates = summary.candidates ?? [];
  const fRohDisplay =
    summary.f_roh_text ||
    (summary.f_roh !== null && summary.f_roh !== undefined
      ? String(summary.f_roh)
      : 'not reported');
  const sizeClassEntries = Object.entries(summary.size_class_counts ?? {});
  const parameterEntries = formatRecordEntries(
    summary.parameters as Record<string, unknown> | undefined,
  );
  const totalEntries = formatRecordEntries(summary.totals);
  const skippedEntries = Object.entries(summary.skipped_counts ?? {});

  return (
    <article className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h5 className="text-base font-semibold text-gray-900">
            {parentLabel} ROH summary
            {summary.sample_name && (
              <span className="ml-2 text-xs font-normal text-gray-600">
                Sample: {summary.sample_name}
              </span>
            )}
          </h5>
          <p className="mt-1 text-xs text-gray-600">
            Genome build: {summary.genome_build || 'not reported'}
            {summary.genome_build_evidence
              ? ` (evidence: ${summary.genome_build_evidence})`
              : ''}
            {summary.length_source ? ` · Length source: ${summary.length_source}` : ''}
            {summary.autosome_length_bp !== null &&
            summary.autosome_length_bp !== undefined
              ? ` · Autosome length: ${formatBp(summary.autosome_length_bp)}`
              : ''}
          </p>
        </div>
        <span
          className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
            summary.data_sufficient
              ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
              : 'border-amber-300 bg-amber-50 text-amber-950'
          }`}
        >
          Data {summary.data_sufficient ? 'sufficient' : 'insufficient'}
        </span>
      </div>

      <dl className="mt-4 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">F_ROH</dt>
          <dd className="mt-0.5 break-words font-semibold text-gray-900">
            {fRohDisplay}
          </dd>
          {summary.f_roh !== null &&
            summary.f_roh !== undefined &&
            summary.f_roh_text &&
            summary.f_roh_text !== String(summary.f_roh) && (
              <dd className="mt-0.5 text-xs text-gray-600">
                Reported numeric value: {String(summary.f_roh)}
              </dd>
            )}
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">Runs</dt>
          <dd className="font-semibold">
            {formatCount(summary.n_runs)}
          </dd>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Total ROH length
          </dt>
          <dd className="font-semibold">
            {formatBp(summary.total_roh_bp)}
          </dd>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Longest run
          </dt>
          <dd className="font-semibold">
            {formatBp(summary.longest_run_bp)}
          </dd>
        </div>
      </dl>

      {summary.f_roh_unavailable_reason && (
        <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
          F_ROH unavailable: {summary.f_roh_unavailable_reason}
        </p>
      )}

      <p className="mt-3 text-xs text-gray-600">
        Sites kept: {formatCount(summary.sites_kept)}
      </p>

      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div>
          <h6 className="mb-1 text-sm font-semibold text-gray-900">
            Caveats
          </h6>
          <BulletList items={summary.caveats} />
        </div>
        <div>
          <h6 className="mb-1 text-sm font-semibold text-gray-900">
            Warnings
          </h6>
          <BulletList items={summary.warnings} />
        </div>
      </div>

      <div className="mt-4">
        <h6 className="mb-2 text-sm font-semibold text-gray-900">
          Runs of homozygosity ({runs.length})
        </h6>
        {runs.length > 0 ? (
          <div className="overflow-x-auto rounded-lg border border-gray-200">
            <table className="min-w-full divide-y divide-gray-200 text-left text-xs">
              <caption className="sr-only">
                Runs of homozygosity for {parentLabel}
              </caption>
              <thead className="bg-gray-50 uppercase tracking-wider text-gray-700">
                <tr>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Chromosome
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Start
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    End
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Length
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Sites
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Het tolerated
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {runs.map((run, index) => (
                  <tr key={`${run.chromosome}-${run.start}-${run.end}-${index}`}>
                    <th scope="row" className="px-3 py-2 font-semibold">
                      {run.chromosome}
                    </th>
                    <td className="px-3 py-2">{run.start.toLocaleString('en-US')}</td>
                    <td className="px-3 py-2">{run.end.toLocaleString('en-US')}</td>
                    <td className="px-3 py-2">{formatBp(run.length_bp)}</td>
                    <td className="px-3 py-2">{run.n_sites}</td>
                    <td className="px-3 py-2">{run.n_het_tolerated ?? 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-gray-500">No runs reported.</p>
        )}
      </div>

      <div className="mt-4">
        <h6 className="mb-2 text-sm font-semibold text-gray-900">
          Homozygous variant candidates in ROH runs ({candidates.length})
        </h6>
        {candidates.length > 0 ? (
          <ul className="space-y-2">
            {candidates.map((candidate, index) => (
              <li
                key={`${candidate.variant_id}-${index}`}
                className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm"
              >
                <p className="font-semibold text-gray-900">
                  {candidate.gene || 'Gene not reported'}{' '}
                  <span className="font-mono text-xs font-normal text-gray-600">
                    {candidate.variant_id}
                  </span>
                </p>
                <p className="mt-1 text-xs text-gray-700">
                  {candidate.condition || 'Condition not reported'} · Run{' '}
                  chr{candidate.run_chromosome}:{candidate.run_start}-
                  {candidate.run_end} · {formatBp(candidate.run_length_bp)}
                </p>
                <p className="mt-1 text-xs text-gray-800">{candidate.note}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-gray-500">No candidates reported.</p>
        )}
      </div>

      {(parameterEntries.length > 0 ||
        totalEntries.length > 0 ||
        sizeClassEntries.length > 0 ||
        skippedEntries.length > 0) && (
        <div className="mt-4">
          <Collapsible title="ROH parameters and totals">
            <div className="space-y-4">
              {parameterEntries.length > 0 && (
                <div>
                  <h6 className="mb-1 text-xs font-semibold text-gray-700">
                    Parameters
                  </h6>
                  <KeyValueList
                    entries={parameterEntries.map(([key, value]) => [
                      key,
                      value === 'true'
                        ? 'Yes'
                        : value === 'false'
                          ? 'No'
                          : value,
                    ])}
                  />
                </div>
              )}
              {totalEntries.length > 0 && (
                <div>
                  <h6 className="mb-1 text-xs font-semibold text-gray-700">
                    Totals
                  </h6>
                  <KeyValueList entries={totalEntries} />
                </div>
              )}
              {sizeClassEntries.length > 0 && (
                <div>
                  <h6 className="mb-1 text-xs font-semibold text-gray-700">
                    Size class counts
                  </h6>
                  <dl className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
                    {sizeClassEntries.map(([key, value]) => (
                      <div key={key} className="flex gap-1">
                        <dt className="font-medium text-gray-600">
                          {formatLabel(key)}:
                        </dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              )}
              {skippedEntries.length > 0 && (
                <div>
                  <h6 className="mb-1 text-xs font-semibold text-gray-700">
                    Sites skipped
                  </h6>
                  <dl className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
                    {skippedEntries.map(([key, value]) => (
                      <div key={key} className="flex gap-1">
                        <dt className="font-medium text-gray-600">
                          {formatLabel(key)}:
                        </dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              )}
            </div>
          </Collapsible>
        </div>
      )}
    </article>
  );
}

export default function RohPanel({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const summaries = result.roh_summaries ?? [];
  return (
    <section aria-labelledby="roh-panel-heading">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 border-b border-gray-200 pb-2">
        <h4
          id="roh-panel-heading"
          className="flex items-center gap-2 text-lg font-semibold text-gray-900"
        >
          <Icon name="timeline" className="text-primary" />
          Runs of homozygosity (ROH) context
        </h4>
        <p className="text-xs text-gray-600">
          Each parent&apos;s autozygosity measure is genomic context only; F_ROH
          does not alter the calculated offspring probabilities.
        </p>
      </div>

      {summaries.length > 0 ? (
        <div className="space-y-4">
          {summaries.map((summary, index) => (
            <RohSummaryCard
              key={`${summary.parent}-${summary.sample_name ?? index}`}
              summary={summary}
            />
          ))}
        </div>
      ) : result.roh_computed === false ? (
        <p className="rounded-xl border border-gray-200 bg-white p-5 text-sm text-gray-600 shadow-sm">
          Runs of homozygosity were not computed for this assessment
          (compute_roh was disabled or not requested).
        </p>
      ) : (
        <p className="rounded-xl border border-gray-200 bg-white p-5 text-sm text-gray-600 shadow-sm">
          No ROH summaries were returned in this assessment.
        </p>
      )}
    </section>
  );
}
