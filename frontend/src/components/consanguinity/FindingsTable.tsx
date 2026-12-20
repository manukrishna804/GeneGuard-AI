import { Fragment, useId, useState } from 'react';
import type {
  FindingVariant,
  RiskFinding,
} from '../../types/consanguinity';
import {
  formatClassification,
  formatInheritance,
  formatProbability,
  formatZygosity,
  findingTypeLabel,
  parseEvidenceOneLine,
  variantDisplayName,
} from './format';
import { BulletList, Icon } from './ui';
function VariantList({
  label,
  variants,
}: {
  label: string;
  variants: FindingVariant[];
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
          return (
            <li
              key={`${variant.variant_id ?? variant.variant_name ?? 'variant'}-${index}`}
              className="rounded-md border border-gray-200 bg-white px-3 py-2"
            >
              <p className="break-words text-sm font-medium text-gray-900">
                {variantDisplayName(variant)}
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
  const visible = (items ?? []).filter(
    (item): item is string => typeof item === 'string' && item.trim() !== '',
  );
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
function FindingDetails({ finding }: { finding: RiskFinding }) {
  const calculation = finding.calculation;
  const parent1Variants = finding.parent1_variants ?? [];
  const parent2Variants = finding.parent2_variants ?? [];
  const hasVariants = parent1Variants.length > 0 || parent2Variants.length > 0;
  const familyDescriptions = (finding.family_context ?? []).map(
    (item) => item.description,
  );
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div className="space-y-4">
        <div>
          <h4 className="mb-1 text-xs font-semibold text-gray-700">
            Variants
          </h4>
          {hasVariants ? (
            <div className="space-y-3">
              <VariantList label="Parent 1" variants={parent1Variants} />
              <VariantList label="Parent 2" variants={parent2Variants} />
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
            {finding.reason || 'No calculation explanation was reported.'}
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
  );
}
export default function FindingsTable({
  findings,
}: {
  findings: RiskFinding[];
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
      <div className="overflow-x-auto rounded-lg border border-gray-200 bg-white">
        <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
          <caption className="sr-only">
            Calculated findings with affected, carrier, and unaffected
            probabilities and expandable details
          </caption>
          <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-600">
            <tr>
              <th scope="col" className="px-4 py-3 font-semibold">
                Gene and condition
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Affected
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Carrier
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Unaffected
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
                    <td className="whitespace-nowrap px-4 py-3 font-semibold text-gray-900">
                      {formatProbability(calculation?.affected_probability)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-gray-900">
                      {formatProbability(calculation?.carrier_probability)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-gray-900">
                      {formatProbability(calculation?.unaffected_probability)}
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
                      <td colSpan={5} className="px-4 py-4">
                        <FindingDetails finding={finding} />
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
