import type {
  AnnotationSummary,
  OffspringRiskAssessmentResponse,
  RohSummaryModel,
  VcfParseSummary,
} from '../../types/consanguinity';
import {
  PARENT_LABELS,
  SCENARIO_LABELS,
  dedupeStrings,
  formatBp,
  formatCount,
  getDiscussionPoints,
  getUncertainFindings,
  variantDisplayName,
} from './format';
import { AffectedEstimateBar } from './OutcomeViz';
import { BulletList, Collapsible } from './ui';

function humanizeSource(source: string | null | undefined): string {
  if (!source) return 'not reported';
  if (source === 'offline_index') return 'offline index';
  if (source === 'live_clinvar') return 'live ClinVar';
  return source.replaceAll('_', ' ');
}

export function ContextNotices({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const summary = result.consanguinity_summary;
  const contextText = result.consanguinity_context?.trim() ?? '';
  const isRelated =
    summary != null &&
    summary.basis !== 'none' &&
    summary.relationship !== 'unrelated' &&
    summary.relationship !== 'unknown' &&
    summary.relationship !== '';
  const parts: string[] = [];
  if (isRelated) {
    if (contextText) parts.push(contextText);
    const relatedness = summary.expected_parental_relatedness_text;
    const inbreeding = summary.expected_offspring_inbreeding_coefficient_text;
    if (relatedness || inbreeding) {
      const values: string[] = [];
      if (relatedness) values.push(`expected parental relatedness ${relatedness}`);
      if (inbreeding) {
        values.push(`expected offspring inbreeding coefficient ${inbreeding}`);
      }
      parts.push(`Reported values: ${values.join('; ')}.`);
    }
  }
  const unmatched = (result.unmatched_family_history ?? [])
    .map((item) => item.description?.trim())
    .filter((item): item is string => Boolean(item));
  if (parts.length === 0 && unmatched.length === 0) return null;
  return (
    <div className="space-y-2">
      {parts.length > 0 && (
        <p
          role="note"
          className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-2.5 text-sm text-sky-950"
        >
          {parts.join(' ')}
        </p>
      )}
      {unmatched.length > 0 && (
        <p
          role="note"
          className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-950"
        >
          <span className="font-semibold">
            Family history not linked to a genetic finding:{' '}
          </span>
          {unmatched.join(' ')}
        </p>
      )}
    </div>
  );
}

function UncertainVariantsPanel({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const findings = getUncertainFindings(result);
  const count = result.uncertain_variant_count ?? 0;
  if (findings.length === 0 && count === 0) return null;
  const seenRows = new Set<string>();
  const rows = findings.flatMap((finding, findingIndex) =>
    [...(finding.parent1_variants ?? []), ...(finding.parent2_variants ?? [])]
      .map((variant, variantIndex) => {
        const gene = variant.gene || finding.gene || 'Gene not reported';
        const variantName = variantDisplayName(variant);
        const dedupeKey = `${gene.toLowerCase()}\u0000${variantName.toLowerCase()}`;
        return {
          key: `${finding.finding_id}-${findingIndex}-${variantIndex}`,
          dedupeKey,
          gene,
          variant: variantName,
        };
      })
      .filter((row) => {
        if (seenRows.has(row.dedupeKey)) return false;
        seenRows.add(row.dedupeKey);
        return true;
      }),
  );
  return (
    <Collapsible
      title="Uncertain variants (excluded from calculation)"
      summary={`(${formatCount(count)})`}
    >
      {rows.length > 0 ? (
        <ul className="divide-y divide-gray-100 text-sm">
          {rows.map((row) => (
            <li
              key={row.key}
              className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-1.5"
            >
              <span className="font-semibold text-gray-900">{row.gene}</span>
              <span className="break-all font-mono text-xs text-gray-700">
                {row.variant}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-gray-600">
          Variant-level details were not reported.
        </p>
      )}
    </Collapsible>
  );
}

function AdditionalEstimatesPanel({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const estimates = result.estimated_risks ?? [];
  if (estimates.length === 0) return null;
  const caveats = dedupeStrings(estimates.map((item) => item.headline_caveat));
  const explanation =
    caveats.length > 0
      ? caveats.join(' ')
      : 'These estimates are model-based approximations and are separate from calculated findings.';
  return (
    <Collapsible title="Additional estimates when a parent's status is unknown">
      <p className="mb-3 text-sm text-gray-700">{explanation}</p>
      <div className="overflow-x-auto rounded-lg border border-gray-200">
        <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
          <caption className="sr-only">
            Model-based additional estimates by gene, scenario, and affected
            probability
          </caption>
          <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-600">
            <tr>
              <th scope="col" className="px-3 py-2 font-semibold">Gene</th>
              <th scope="col" className="px-3 py-2 font-semibold">Scenario</th>
              <th scope="col" className="px-3 py-2 font-semibold">Affected</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200">
            {estimates.map((estimate, index) => (
              <tr key={`${estimate.finding_id}-${estimate.scenario}-${index}`}>
                <th scope="row" className="px-3 py-2 font-semibold text-gray-900">
                  {estimate.gene || 'Gene not reported'}
                </th>
                <td className="px-3 py-2 text-gray-800">
                  {SCENARIO_LABELS[estimate.scenario] ?? 'Other scenario'}
                </td>
                <td className="min-w-[190px] px-3 py-2 text-gray-900">
                  <AffectedEstimateBar value={estimate.affected_probability} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Collapsible>
  );
}

function ClinicalDiscussionPanel({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const points = getDiscussionPoints(result);
  if (points.length === 0) return null;
  const disclaimers = dedupeStrings(
    (result.interventions ?? []).map((intervention) => intervention.disclaimer),
  );
  return (
    <Collapsible title="Points for clinical discussion">
      <ul className="space-y-3">
        {points.map((point) => (
          <li key={point.key}>
            <p className="text-sm font-semibold text-gray-900">{point.option}</p>
            <p className="mt-0.5 break-words text-sm text-gray-700">
              {point.reason}
            </p>
          </li>
        ))}
      </ul>
      {disclaimers.length > 0 && (
        <p className="mt-3 text-xs text-gray-600">{disclaimers.join(' ')}</p>
      )}
    </Collapsible>
  );
}

function rohSummaryLine(summary: RohSummaryModel): string {
  const parent = PARENT_LABELS[summary.parent] ?? summary.parent;
  if (summary.f_roh_text) {
    return `${parent}: F_ROH ${summary.f_roh_text}; ${formatCount(
      summary.n_runs,
    )} run(s), total ${formatBp(summary.total_roh_bp)}, longest ${formatBp(
      summary.longest_run_bp,
    )}.`;
  }
  if (summary.f_roh_unavailable_reason) {
    return `${parent}: ${summary.f_roh_unavailable_reason}`;
  }
  return `${parent}: ROH not available.`;
}

function ParentFileSummary({
  parent,
  parseSummary,
  annotationSummary,
}: {
  parent: 'parent1' | 'parent2';
  parseSummary?: VcfParseSummary;
  annotationSummary?: AnnotationSummary;
}) {
  return (
    <div>
      <h5 className="text-xs font-semibold text-gray-800">
        {PARENT_LABELS[parent]}
      </h5>
      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-gray-700">
        {parseSummary && (
          <li>
            VCF: {formatCount(parseSummary.records_read)} records read,{' '}
            {formatCount(parseSummary.variants_returned)} variants returned;
            genome build {parseSummary.genome_build || 'unknown'}.
          </li>
        )}
        {annotationSummary && (
          <li>
            Annotation: {formatCount(annotationSummary.annotated)} annotated,{' '}
            {formatCount(annotationSummary.not_found)} not found,{' '}
            {formatCount(annotationSummary.failed)} failed; source{' '}
            {humanizeSource(annotationSummary.annotation_source)}; assembly{' '}
            {annotationSummary.assembly || 'not reported'}.
          </li>
        )}
        {!parseSummary && !annotationSummary && (
          <li>No file summary was reported.</li>
        )}
      </ul>
    </div>
  );
}

function MethodPanel({ result }: { result: OffspringRiskAssessmentResponse }) {
  const limitations = dedupeStrings(result.limitations);
  const warnings = dedupeStrings(result.warnings);
  const parseSummaries = result.parsing_summaries ?? [];
  const annotationSummaries = result.annotation_summaries ?? [];
  const rohSummaries = result.roh_summaries ?? [];
  const unclassified = result.unclassified_variant_count ?? 0;
  const uncertain = result.uncertain_variant_count ?? 0;
  return (
    <Collapsible title="Method, data quality and limitations">
      <div className="space-y-4">
        {limitations.length > 0 && (
          <div>
            <h4 className="mb-1 text-sm font-semibold text-gray-900">
              Limitations
            </h4>
            <BulletList items={limitations} className="text-xs text-gray-800" />
          </div>
        )}
        {warnings.length > 0 && (
          <div>
            <h4 className="mb-1 text-sm font-semibold text-gray-900">Warnings</h4>
            <BulletList items={warnings} className="text-xs text-gray-800" />
          </div>
        )}
        <div>
          <h4 className="mb-2 text-sm font-semibold text-gray-900">
            Files and annotation
          </h4>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {(['parent1', 'parent2'] as const).map((parent) => (
              <ParentFileSummary
                key={parent}
                parent={parent}
                parseSummary={parseSummaries.find((item) => item.parent === parent)}
                annotationSummary={annotationSummaries.find(
                  (item) => item.parent === parent,
                )}
              />
            ))}
          </div>
        </div>
        <div>
          <h4 className="mb-1 text-sm font-semibold text-gray-900">
            Variant counts
          </h4>
          <ul className="list-disc space-y-0.5 pl-5 text-xs text-gray-700">
            <li>Unclassified variants: {formatCount(unclassified)}</li>
            <li>Uncertain variants excluded: {formatCount(uncertain)}</li>
            <li>Benign variants: not reported separately by the server</li>
          </ul>
        </div>
        {rohSummaries.length > 0 && (
          <div>
            <h4 className="mb-1 text-sm font-semibold text-gray-900">
              Runs of homozygosity
            </h4>
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-gray-700">
              {rohSummaries.map((summary) => (
                <li key={summary.parent}>{rohSummaryLine(summary)}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Collapsible>
  );
}

export default function SecondaryPanels({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  return (
    <div className="space-y-4">
      <UncertainVariantsPanel result={result} />
      <ContextNotices result={result} />
      <AdditionalEstimatesPanel result={result} />
      <ClinicalDiscussionPanel result={result} />
      <MethodPanel result={result} />
    </div>
  );
}
