import { Fragment, useId, useState } from 'react';
import type { ReactNode } from 'react';
import type {
  FindingVariant,
  ParentSex,
  RiskFinding,
} from '../../types/consanguinity';
import {
  formatBackendText,
  formatClassification,
  formatInheritance,
  formatInheritanceSource,
  formatProbability,
  formatZygosity,
  findingTypeLabel,
  parentGenotypeWords,
  parseEvidenceOneLine,
  variantDisplay,
} from './format';
import OutcomeDiagram, {
  OutcomeBar,
  OutcomeLegend,
  TransmissionBar,
} from './OutcomeViz';
import { BulletList, Icon } from './ui';

function VariantList({
  label,
  variants,
  genomeBuild,
}: {
  label: string;
  variants: FindingVariant[];
  genomeBuild?: string | null;
}) {
  if (variants.length === 0) {
    return null;
  }
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold text-gray-700">{label}</h4>
      <ul className="space-y-2">
        {variants.map((variant, index) => {
          const evidence = parseEvidenceOneLine(variant.evidence_sources);
          const display = variantDisplay(variant, genomeBuild);
          return (
            <li
              key={`${variant.variant_id ?? variant.variant_name ?? 'variant'}-${index}`}
              className="rounded-md border border-gray-200 bg-white px-3 py-2"
            >
              <p className="break-words text-sm font-medium text-gray-900">
                {display.primary}
                {display.build && (
                  <span className="ml-1 text-[11px] font-normal text-gray-600">
                    ({display.build})
                  </span>
                )}
              </p>
              <p className="text-xs text-gray-600">
                {variant.gene || 'Gene not reported'} ·{' '}
                {formatClassification(variant.classification)} ·{' '}
                {formatZygosity(variant.zygosity)}
                {variant.genotype ? ` · ${variant.genotype}` : ''}
              </p>
              {evidence && (
                <p className="mt-1 break-words text-xs text-gray-700">
                  {evidence}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function DetailBlock({
  title,
  items,
}: {
  title: string;
  items: Array<string | null | undefined> | null | undefined;
}) {
  const visible = (items ?? [])
    .filter((item): item is string => typeof item === 'string' && item.trim() !== '')
    .map((item) => formatBackendText(item));
  if (visible.length === 0) {
    return null;
  }
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold text-gray-700">{title}</h4>
      <BulletList items={visible} className="text-xs text-gray-800" />
    </div>
  );
}

function Step({
  number,
  title,
  className = '',
  children,
}: {
  number: number;
  title: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <li className={`rounded-md border border-gray-200 bg-white p-3 ${className}`}>
      <p className="flex items-center gap-2 text-xs font-semibold text-gray-900">
        <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-primary text-[11px] font-bold text-white">
          {number}
        </span>
        {title}
      </p>
      <div className="mt-1.5 space-y-1 text-xs text-gray-800">{children}</div>
    </li>
  );
}

function variantStepLines(finding: RiskFinding): string[] {
  const gene = finding.gene || 'Gene not assigned';
  const groups: Array<[string, FindingVariant[]]> = [
    ['Parent 1', finding.parent1_variants ?? []],
    ['Parent 2', finding.parent2_variants ?? []],
  ];
  return groups.map(([label, variants]) => {
    if (variants.length === 0) {
      return `${label}: no qualifying variant listed`;
    }
    const classifications = variants
      .map((variant) => `${variant.gene || gene} · ${formatClassification(variant.classification)}`)
      .join('; ');
    return `${label}: ${classifications}`;
  });
}

function negativeTestNote(finding: RiskFinding): {
  note: string;
  residual: string | null;
} | null {
  const parent1 = (finding.parent1_status ?? '').trim().toLowerCase() === 'tested_negative';
  const parent2 = (finding.parent2_status ?? '').trim().toLowerCase() === 'tested_negative';
  if (!parent1 && !parent2) return null;
  const parent =
    parent1 && parent2 ? 'Parent 1 and Parent 2' : parent1 ? 'Parent 1' : 'Parent 2';
  const residual =
    (finding.caveats ?? []).find((caveat) =>
      /residual|negative[\s-]?test/i.test(caveat),
    ) ?? null;
  return {
    note: `Calculation is based on a reported negative test for ${
      finding.gene || 'this gene'
    } (${parent}).`,
    residual,
  };
}

function FindingSteps({
  finding,
  parent1Sex,
  parent2Sex,
  parent1GenomeBuild,
  parent2GenomeBuild,
}: {
  finding: RiskFinding;
  parent1Sex: ParentSex;
  parent2Sex: ParentSex;
  parent1GenomeBuild?: string | null;
  parent2GenomeBuild?: string | null;
}) {
  const calc = finding.calculation;
  const note = negativeTestNote(finding);
  const hasOutcomeProbabilities =
    calc != null &&
    (typeof calc.affected_probability === 'number' ||
      typeof calc.carrier_probability === 'number' ||
      typeof calc.unaffected_probability === 'number');
  return (
    <section aria-label="How this result was determined">
      <h4 className="mb-2 text-sm font-semibold text-gray-900">
        How this result was determined
      </h4>
      <ol className="grid gap-3 md:grid-cols-2">
        <Step number={1} title="Variant found">
          {variantStepLines(finding).map((line) => (
            <p key={line} className="break-words">
              {line}
            </p>
          ))}
        </Step>
        <Step number={2} title="Condition and inheritance model">
          <p className="break-words">
            {finding.condition || 'Condition not reported'} ·{' '}
            {formatInheritance(finding.inheritance)} (
            {formatInheritanceSource(finding.inheritance_source)})
          </p>
        </Step>
        <Step number={3} title="Parent genotypes">
          <p>Parent 1: {parentGenotypeWords(finding.parent1_status)}</p>
          <p>Parent 2: {parentGenotypeWords(finding.parent2_status)}</p>
        </Step>
        <Step number={4} title="Possible offspring outcomes" className="md:col-span-2">
          <OutcomeDiagram
            finding={finding}
            parent1Sex={parent1Sex}
            parent2Sex={parent2Sex}
            parent1GenomeBuild={parent1GenomeBuild}
            parent2GenomeBuild={parent2GenomeBuild}
          />
          {hasOutcomeProbabilities && calc && (
            <OutcomeBar
              affected={calc.affected_probability}
              carrier={calc.carrier_probability}
              unaffected={calc.unaffected_probability}
            />
          )}
          {note && (
            <div className="mt-2 border-t border-gray-100 pt-2">
              <p className="font-medium text-gray-900">{note.note}</p>
              {note.residual && (
                <p className="mt-0.5 break-words text-gray-700">
                  {formatBackendText(note.residual)}
                </p>
              )}
            </div>
          )}
        </Step>
      </ol>
    </section>
  );
}

function FindingDetails({
  finding,
  parent1Sex,
  parent2Sex,
  parent1GenomeBuild,
  parent2GenomeBuild,
}: {
  finding: RiskFinding;
  parent1Sex: ParentSex;
  parent2Sex: ParentSex;
  parent1GenomeBuild?: string | null;
  parent2GenomeBuild?: string | null;
}) {
  const calculation = finding.calculation;
  const parent1Variants = finding.parent1_variants ?? [];
  const parent2Variants = finding.parent2_variants ?? [];
  const hasVariants = parent1Variants.length > 0 || parent2Variants.length > 0;
  const familyDescriptions = (finding.family_context ?? []).map(
    (item) => item.description,
  );
  return (
    <div className="space-y-4">
      <FindingSteps
        finding={finding}
        parent1Sex={parent1Sex}
        parent2Sex={parent2Sex}
        parent1GenomeBuild={parent1GenomeBuild}
        parent2GenomeBuild={parent2GenomeBuild}
      />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="space-y-4">
          <div>
            <h4 className="mb-1 text-xs font-semibold text-gray-700">
              Variants
            </h4>
            {hasVariants ? (
              <div className="space-y-3">
                <VariantList
                  label="Parent 1"
                  variants={parent1Variants}
                  genomeBuild={parent1GenomeBuild}
                />
                <VariantList
                  label="Parent 2"
                  variants={parent2Variants}
                  genomeBuild={parent2GenomeBuild}
                />
              </div>
            ) : (
              <p className="text-xs text-gray-600">
                No variant detail was reported.
              </p>
            )}
          </div>
          <div>
            <h4 className="mb-1 text-xs font-semibold text-gray-700">
              Why calculated
            </h4>
            <p className="break-words text-xs text-gray-800">
              {finding.reason
                ? formatBackendText(finding.reason)
                : 'No calculation explanation was reported.'}
            </p>
            {calculation?.clinical_affected_probability != null && (
              <p className="mt-1 text-xs text-gray-800">
                Clinical affected probability:{' '}
                {formatProbability(
                  calculation.clinical_affected_probability,
                )}
              </p>
            )}
          </div>
        </div>
        <div className="space-y-4">
          <DetailBlock title="Caveats" items={finding.caveats} />
          <DetailBlock
            title="Missing evidence"
            items={finding.missing_evidence}
          />
          <DetailBlock title="Family history" items={familyDescriptions} />
          <DetailBlock
            title="Consanguinity"
            items={finding.consanguinity_context}
          />
          <DetailBlock
            title="Runs of homozygosity"
            items={finding.roh_context}
          />
        </div>
      </div>
    </div>
  );
}

export default function FindingsTable({
  findings,
  parent1Sex = 'unknown',
  parent2Sex = 'unknown',
  parent1GenomeBuild = null,
  parent2GenomeBuild = null,
}: {
  findings: RiskFinding[];
  parent1Sex?: ParentSex;
  parent2Sex?: ParentSex;
  parent1GenomeBuild?: string | null;
  parent2GenomeBuild?: string | null;
}) {
  const baseId = useId();
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  if (findings.length === 0) {
    return null;
  }
  const idBase = baseId.replace(/[^a-zA-Z0-9_-]/g, '');
  return (
    <section aria-labelledby="findings-heading">
      <h3 id="findings-heading" className="mb-2 text-lg font-semibold text-gray-900">
        Findings
      </h3>
      <OutcomeLegend className="mb-2" />
      <div className="overflow-x-auto rounded-lg border border-gray-200 bg-white">
        <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
          <caption className="sr-only">
            Calculated findings with offspring outcome probabilities and
            expandable details
          </caption>
          <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-600">
            <tr>
              <th scope="col" className="px-4 py-3 font-semibold">
                Gene and condition
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Offspring outcomes
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                <span className="sr-only">Details</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200 align-top">
            {findings.map((finding, index) => {
              const rowKey = `${finding.finding_id}-${index}`;
              const detailId = `${idBase}-finding-${index}`;
              const isOpen = Boolean(expanded[rowKey]);
              const calculation = finding.calculation;
              const hasOutcomeProbabilities =
                typeof calculation?.affected_probability === 'number' ||
                typeof calculation?.carrier_probability === 'number' ||
                typeof calculation?.unaffected_probability === 'number';
              return (
                <Fragment key={rowKey}>
                  <tr>
                    <th scope="row" className="px-4 py-3">
                      <p className="font-semibold text-gray-900">
                        {finding.gene || 'Gene not assigned'}
                      </p>
                      <p className="break-words text-sm font-normal text-gray-700">
                        {finding.condition || 'Condition not reported'}
                      </p>
                      <p className="mt-0.5 text-xs font-normal text-gray-600">
                        {findingTypeLabel(finding.finding_type)}
                        {finding.inheritance
                          ? ` · ${formatInheritance(finding.inheritance)}`
                          : ''}
                      </p>
                    </th>
                    <td className="px-4 py-3 align-middle">
                      <div className="min-w-[210px] max-w-xs">
                        {hasOutcomeProbabilities ? (
                          <OutcomeBar
                            affected={calculation?.affected_probability}
                            carrier={calculation?.carrier_probability}
                            unaffected={calculation?.unaffected_probability}
                            compact
                          />
                        ) : calculation?.transmission_probability != null ? (
                          <TransmissionBar value={calculation.transmission_probability} />
                        ) : (
                          <span className="text-xs text-gray-600">Not calculated</span>
                        )}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        aria-controls={detailId}
                        aria-label={`${isOpen ? 'Hide' : 'Show'} details for ${
                          finding.gene || finding.condition || 'finding'
                        }`}
                        onClick={() =>
                          setExpanded((current) => ({
                            ...current,
                            [rowKey]: !isOpen,
                          }))
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                      >
                        <Icon
                          name={isOpen ? 'expand_less' : 'expand_more'}
                          className="text-base"
                        />
                        {isOpen ? 'Hide details' : 'Details'}
                      </button>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr id={detailId} className="bg-gray-50">
                      <td colSpan={3} className="px-4 py-4">
                        <FindingDetails
                          finding={finding}
                          parent1Sex={parent1Sex}
                          parent2Sex={parent2Sex}
                          parent1GenomeBuild={parent1GenomeBuild}
                          parent2GenomeBuild={parent2GenomeBuild}
                        />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
