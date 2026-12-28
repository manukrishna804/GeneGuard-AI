import type {
  AnnotationSummary,
  OffspringRiskAssessmentResponse,
  RohSummaryModel,
  VcfParseSummary,
} from '../../types/consanguinity';
import {
  PARENT_LABELS,
  buildDataSourcesAttribution,
  dedupeStrings,
  formatBackendText,
  formatBp,
  formatCount,
  formatEnumLabel,
  getDiscussionPoints,
  getGenomeBuild,
  getUniqueUncertainVariants,
  variantDisplay,
} from './format';
import { AffectedEstimateBar } from './OutcomeViz';
import { BulletList, Collapsible } from './ui';

function humanizeSource(source: string | null | undefined): string {
  if (!source) return 'not reported';
  return formatEnumLabel(source, { inline: true });
}

const SKIP_REASON_ORDER: string[] = [
  'population not specified',
  'population not in the frequency table',
  'gene not in the frequency table',
  'detection rate missing from the carrier-frequency row',
];

function describeSkippedReason(reason: string): string {
  const lower = reason.toLowerCase();
  if (lower.includes('population not specified')) return 'population not specified';
  if (lower.includes('is not present in the carrier-frequency table')) {
    return 'population not in the frequency table';
  }
  if (lower.includes('gene is missing from the carrier-frequency table')) {
    return 'gene not in the frequency table';
  }
  if (lower.includes('detection_rate is missing')) {
    return 'detection rate missing from the carrier-frequency row';
  }
  return reason.replace(/[.;\s]+$/, '').trim();
}

function groupWarnings(rawWarnings: string[]): string[] {
  const warnings = dedupeStrings(rawWarnings);
  interface SkipGroup {
    residual: boolean;
    genes: Set<string>;
    phrases: Set<string>;
  }
  type ParsedWarning =
    | { kind: 'skip'; key: 'estimate' | 'residual' }
    | { kind: 'text'; text: string };
  const groups = new Map<string, SkipGroup>();
  const parsed: ParsedWarning[] = [];
  for (const warning of warnings) {
    const match = warning.match(
      /^Bayesian (residual-risk )?estimate for (.+?) skipped:\s*(.+)$/i,
    );
    if (!match) {
      parsed.push({ kind: 'text', text: warning });
      continue;
    }
    const key = match[1] ? 'residual' : 'estimate';
    const gene = match[2].trim();
    const phrase = describeSkippedReason(match[3]);
    let group = groups.get(key);
    if (!group) {
      group = { residual: key === 'residual', genes: new Set(), phrases: new Set() };
      groups.set(key, group);
    }
    group.genes.add(gene);
    group.phrases.add(phrase);
    parsed.push({ kind: 'skip', key });
  }
  const emitted = new Set<string>();
  const output: string[] = [];
  for (const item of parsed) {
    if (item.kind === 'text') {
      output.push(formatBackendText(item.text));
      continue;
    }
    if (emitted.has(item.key)) continue;
    emitted.add(item.key);
    const group = groups.get(item.key);
    if (!group) continue;
    const genes = Array.from(group.genes)
      .sort((a, b) => a.localeCompare(b))
      .join(', ');
    const phrases = Array.from(group.phrases).sort((a, b) => {
      const aIndex = SKIP_REASON_ORDER.indexOf(a);
      const bIndex = SKIP_REASON_ORDER.indexOf(b);
      if (aIndex !== -1 && bIndex !== -1) return aIndex - bIndex;
      if (aIndex !== -1) return -1;
      if (bIndex !== -1) return 1;
      return a.localeCompare(b);
    });
    const label = group.residual
      ? 'Model-based residual-risk estimates'
      : 'Model-based estimates';
    output.push(formatBackendText(`${label} were skipped for ${genes} (${phrases.join(' or ')}).`));
  }
  return output;
}

export function ContextNotices({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const summary = result.consanguinity_summary;
  const contextText = formatBackendText(result.consanguinity_context?.trim() ?? '');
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
    .map((item) => formatBackendText(item.description?.trim()))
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
  const rows = getUniqueUncertainVariants(result);
  const count = rows.length;
  if (rows.length === 0 && (result.uncertain_variant_count ?? 0) === 0) return null;
  return (
    <Collapsible
      title="Uncertain variants (excluded from calculation)"
      summary={`(${formatCount(count)})`}
    >
      {rows.length > 0 ? (
        <ul className="divide-y divide-gray-100 text-sm">
          {rows.map((row) => {
            const genomeBuild = getGenomeBuild(
              result,
              row.parents.length > 0 ? row.parents : undefined,
            );
            const display = variantDisplay(row.variant, genomeBuild);
            return (
              <li
                key={row.key}
                className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-1.5"
              >
                <span className="font-semibold text-gray-900">{row.gene}</span>
                <span className="break-all font-mono text-xs text-gray-700">
                  {display.primary}
                  {display.build && (
                    <span className="ml-1 font-sans text-[11px] text-gray-500">
                      ({display.build})
                    </span>
                  )}
                </span>
                {row.parents.length > 1 && (
                  <span className="text-xs text-gray-600">(both parents)</span>
                )}
              </li>
            );
          })}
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
                  {formatEnumLabel(estimate.scenario) || 'Other scenario'}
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
            <p className="text-sm font-semibold text-gray-900">
              {formatBackendText(point.option)}
            </p>
            <p className="mt-0.5 break-words text-sm text-gray-700">
              {formatBackendText(point.reason)}
            </p>
          </li>
        ))}
      </ul>
      {disclaimers.length > 0 && (
        <p className="mt-3 text-xs text-gray-600">
          {disclaimers.map(formatBackendText).join(' ')}
        </p>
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
    return `${parent}: ${formatBackendText(summary.f_roh_unavailable_reason)}`;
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

function MethodPanel({
  result,
  indexedAt,
}: {
  result: OffspringRiskAssessmentResponse;
  indexedAt?: string | null;
}) {
  const limitations = dedupeStrings(result.limitations).map(formatBackendText);
  const warnings = groupWarnings(result.warnings ?? []);
  const parseSummaries = result.parsing_summaries ?? [];
  const annotationSummaries = result.annotation_summaries ?? [];
  const rohSummaries = result.roh_summaries ?? [];
  const unclassified = result.unclassified_variant_count ?? 0;
  const uncertain = getUniqueUncertainVariants(result).length;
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
        <div>
          <h4 className="mb-1 text-sm font-semibold text-gray-900">
            Data sources
          </h4>
          <p className="text-xs text-gray-700">
            {buildDataSourcesAttribution(indexedAt)}
          </p>
        </div>
      </div>
    </Collapsible>
  );
}

export default function SecondaryPanels({
  result,
  indexedAt,
}: {
  result: OffspringRiskAssessmentResponse;
  indexedAt?: string | null;
}) {
  return (
    <div className="space-y-4">
      <UncertainVariantsPanel result={result} />
      <ContextNotices result={result} />
      <AdditionalEstimatesPanel result={result} />
      <ClinicalDiscussionPanel result={result} />
      <MethodPanel result={result} indexedAt={indexedAt} />
    </div>
  );
}
