import type {
  OffspringRiskAssessmentResponse,
  ParentId,
  VcfParseSummary,
} from '../../types/consanguinity';
import { PARENT_LABELS, SKIP_REASON_LABELS } from './constants';
import { formatCount } from './format';
import { KeyValueList } from './FindingParts';
import { BulletList, Icon } from './ui';

function parentLabel(parent: ParentId | string): string {
  return PARENT_LABELS[parent as ParentId] ?? parent;
}

function ParseSummaryCard({ summary }: { summary: VcfParseSummary }) {
  const skippedEntries = Object.entries(summary.skipped_counts ?? {});
  return (
    <article className="rounded-lg border border-gray-200 bg-gray-50 p-4">
      <h4 className="text-sm font-semibold text-gray-900">
        {parentLabel(summary.parent)} VCF parse summary
      </h4>
      <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
        <div className="flex flex-wrap gap-1">
          <dt className="font-medium text-gray-600">Sample name:</dt>
          <dd>{summary.sample_name || 'not reported'}</dd>
        </div>
        <div className="flex flex-wrap gap-1">
          <dt className="font-medium text-gray-600">Genome build:</dt>
          <dd>{summary.genome_build || 'unknown'}</dd>
        </div>
        <div className="flex flex-wrap gap-1 sm:col-span-2">
          <dt className="font-medium text-gray-600">Build evidence:</dt>
          <dd className="break-all">
            {summary.genome_build_evidence || 'not reported'}
          </dd>
        </div>
        <div className="flex flex-wrap gap-1">
          <dt className="font-medium text-gray-600">Records read:</dt>
          <dd>{formatCount(summary.records_read)}</dd>
        </div>
        <div className="flex flex-wrap gap-1">
          <dt className="font-medium text-gray-600">
            Variants returned:
          </dt>
          <dd>{formatCount(summary.variants_returned)}</dd>
        </div>
        <div className="flex flex-wrap gap-1">
          <dt className="font-medium text-gray-600">
            Reference genotype records:
          </dt>
          <dd>{formatCount(summary.reference_genotype_records)}</dd>
        </div>
      </dl>

      <div className="mt-3">
        <h5 className="text-xs font-semibold text-gray-700">
          Skipped record counts
        </h5>
        {skippedEntries.length > 0 ? (
          <ul className="mt-1 space-y-1 text-xs">
            {skippedEntries.map(([reason, count]) => (
              <li key={reason} className="flex flex-wrap justify-between gap-2">
                <span className="text-gray-800">
                  {SKIP_REASON_LABELS[reason] ?? reason.replaceAll('_', ' ')}{' '}
                  <span className="font-mono text-[11px] text-gray-500">
                    ({reason})
                  </span>
                </span>
                <span className="font-semibold text-gray-900">
                  {formatCount(count)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-xs text-gray-500">
            No skipped records reported.
          </p>
        )}
      </div>

      <div className="mt-3">
        <h5 className="text-xs font-semibold text-gray-700">Warnings</h5>
        <div className="mt-1">
          <BulletList items={summary.warnings} className="text-xs" />
        </div>
      </div>
    </article>
  );
}

export default function DataQualitySection({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const parseSummaries = result.parsing_summaries ?? [];
  const annotationSummaries = result.annotation_summaries ?? [];
  const warnings = result.warnings ?? [];
  const comparisonEntries = Object.entries(
    result.parent_comparison_counts ?? {},
  ).map(([key, value]) => [key, String(value)] as [string, string]);
  const unclassified = result.unclassified_variant_count ?? 0;

  return (
    <section aria-labelledby="data-quality-heading">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-gray-200 pb-2">
        <h3
          id="data-quality-heading"
          className="flex items-center gap-2 text-xl font-semibold text-gray-900"
        >
          <Icon name="monitor_heart" className="text-primary" />
          Data quality and diagnostics
        </h3>
      </div>

      {warnings.length > 0 && (
        <div
          role="status"
          className="mb-5 rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
        >
          <h4 className="mb-1 flex items-center gap-2 text-sm font-semibold">
            <Icon name="warning" className="text-base text-amber-700" />
            Assessment warnings
          </h4>
          <BulletList items={warnings} className="text-amber-950" />
        </div>
      )}

      <div className="space-y-5">
        <div>
          <h4 className="mb-2 text-base font-semibold text-gray-900">
            VCF parsing summaries
          </h4>
          {parseSummaries.length > 0 ? (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {parseSummaries.map((summary, index) => (
                <ParseSummaryCard
                  key={`${summary.parent}-${summary.sample_name ?? index}`}
                  summary={summary}
                />
              ))}
            </div>
          ) : (
            <p className="text-sm text-gray-500">
              No VCF parsing summaries were reported.
            </p>
          )}
        </div>

        <div>
          <h4 className="mb-2 text-base font-semibold text-gray-900">
            Annotation summaries
          </h4>
          {annotationSummaries.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm">
              <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
                <caption className="sr-only">
                  Per-parent annotation outcome summaries
                </caption>
                <thead className="bg-gray-50 text-xs uppercase tracking-wider text-gray-700">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Parent
                    </th>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Annotation source
                    </th>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Assembly
                    </th>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Variants total
                    </th>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Annotated
                    </th>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Not found
                    </th>
                    <th scope="col" className="px-4 py-3 font-semibold">
                      Failed
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {annotationSummaries.map((summary, index) => (
                    <tr key={`${summary.parent}-${index}`}>
                      <th
                        scope="row"
                        className="whitespace-nowrap px-4 py-3 font-medium text-gray-900"
                      >
                        {parentLabel(summary.parent)}
                      </th>
                      <td className="px-4 py-3">
                        {summary.annotation_source || 'not reported'}
                      </td>
                      <td className="px-4 py-3">
                        {summary.assembly || 'not reported'}
                      </td>
                      <td className="px-4 py-3">
                        {formatCount(summary.variants_total)}
                      </td>
                      <td className="px-4 py-3">
                        {formatCount(summary.annotated)}
                      </td>
                      <td className="px-4 py-3">
                        {formatCount(summary.not_found)}
                      </td>
                      <td className="px-4 py-3">
                        {formatCount(summary.failed)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-gray-500">
              No annotation summaries were reported.
            </p>
          )}
        </div>

        {(comparisonEntries.length > 0 || unclassified > 0) && (
          <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
            <h4 className="mb-2 text-base font-semibold text-gray-900">
              Additional response diagnostics
            </h4>
            <div className="space-y-3">
              <p className="text-sm text-gray-800">
                Unclassified variant count:{' '}
                <span className="font-semibold">{unclassified}</span>
              </p>
              {comparisonEntries.length > 0 && (
                <div>
                  <h5 className="mb-1 text-xs font-semibold text-gray-700">
                    Parent comparison counts
                  </h5>
                  <KeyValueList entries={comparisonEntries} />
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
