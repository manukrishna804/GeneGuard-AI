import type { RiskFinding } from '../../types/consanguinity';
import {
  ELIGIBILITY_CHIP_CLASSES,
  ELIGIBILITY_LABELS,
  FINDING_TYPE_LABELS,
} from './constants';
import { BulletList, Collapsible, Icon, StatusChip } from './ui';
import { FamilyContextList, VariantList } from './FindingParts';
import { formatLabel, formatProbability } from './format';

function ProbabilityTile({
  label,
  value,
  tone = 'default',
}: {
  label: string;
  value: number | null | undefined;
  tone?: 'affected' | 'carrier' | 'unaffected' | 'clinical' | 'default';
}) {
  const toneClass =
    tone === 'affected'
      ? 'border-red-200 bg-red-50 text-red-950'
      : tone === 'carrier'
        ? 'border-amber-200 bg-amber-50 text-amber-950'
        : tone === 'unaffected'
          ? 'border-emerald-200 bg-emerald-50 text-emerald-950'
          : tone === 'clinical'
            ? 'border-violet-200 bg-violet-50 text-violet-950'
            : 'border-gray-200 bg-gray-50 text-gray-900';
  return (
    <div className={`rounded-lg border p-3 ${toneClass}`}>
      <dt className="text-xs font-medium opacity-80">{label}</dt>
      <dd className="mt-1 text-xl font-bold">{formatProbability(value)}</dd>
    </div>
  );
}

export default function FindingCard({ finding }: { finding: RiskFinding }) {
  const calculation = finding.calculation;
  const eligibility =
    finding.eligibility ?? 'not_calculable';
  const parent1Variants = finding.parent1_variants ?? [];
  const parent2Variants = finding.parent2_variants ?? [];
  const caveats = finding.caveats ?? [];
  const missingEvidence = finding.missing_evidence ?? [];
  const familyContext = finding.family_context ?? [];
  const consanguinityContext = finding.consanguinity_context ?? [];
  const rohContext = finding.roh_context ?? [];
  const assumptions = calculation?.assumptions ?? [];
  const trace = calculation?.trace ?? [];
  const genotypeProbabilities = Object.entries(
    calculation?.genotype_probabilities ?? {},
  );
  const byOffspringSex = Object.entries(calculation?.by_offspring_sex ?? {});

  return (
    <article className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            {finding.gene && (
              <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-xs font-bold text-blue-900">
                {finding.gene}
              </span>
            )}
            <StatusChip className={ELIGIBILITY_CHIP_CLASSES[eligibility]}>
              {ELIGIBILITY_LABELS[eligibility] ?? formatLabel(eligibility)}
            </StatusChip>
            <span className="text-xs font-medium text-gray-600">
              {FINDING_TYPE_LABELS[finding.finding_type] ??
                formatLabel(finding.finding_type)}
            </span>
          </div>
          <h4 className="break-words text-lg font-semibold text-gray-900">
            {finding.condition || 'Condition not reported'}
          </h4>
        </div>
        <span className="text-xs text-gray-500">
          Finding ID: {finding.finding_id}
        </span>
      </div>

      <dl className="mt-4 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">Inheritance</dt>
          <dd className="mt-0.5 font-semibold text-gray-900">
            {formatLabel(finding.inheritance)}
          </dd>
          {finding.inheritance_source && (
            <dd className="mt-0.5 text-xs text-gray-600">
              Source: {finding.inheritance_source}
            </dd>
          )}
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Parent 1 status
          </dt>
          <dd className="mt-0.5 font-semibold text-gray-900">
            {finding.parent1_status || 'not reported'}
          </dd>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Parent 2 status
          </dt>
          <dd className="mt-0.5 font-semibold text-gray-900">
            {finding.parent2_status || 'not reported'}
          </dd>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
          <dt className="text-xs font-medium text-gray-600">
            Eligibility reason
          </dt>
          <dd className="mt-0.5 break-words text-gray-900">
            {finding.reason || 'not reported'}
          </dd>
          <dd className="mt-1 font-mono text-[11px] text-gray-500">
            {finding.reason_code}
          </dd>
        </div>
      </dl>

      <div className="mt-4">
        <h5 className="mb-2 text-sm font-semibold text-gray-900">
          Reported offspring probabilities
        </h5>
        {calculation ? (
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <ProbabilityTile
              label="Affected"
              value={calculation.affected_probability}
              tone="affected"
            />
            <ProbabilityTile
              label="Carrier"
              value={calculation.carrier_probability}
              tone="carrier"
            />
            <ProbabilityTile
              label="Unaffected"
              value={calculation.unaffected_probability}
              tone="unaffected"
            />
            {calculation.clinical_affected_probability !== null &&
              calculation.clinical_affected_probability !== undefined && (
                <ProbabilityTile
                  label="Clinical affected probability"
                  value={calculation.clinical_affected_probability}
                  tone="clinical"
                />
              )}
            {calculation.transmission_probability !== null &&
              calculation.transmission_probability !== undefined && (
                <ProbabilityTile
                  label="Transmission probability"
                  value={calculation.transmission_probability}
                />
              )}
          </dl>
        ) : (
          <p className="text-sm text-gray-500">
            Calculation probabilities were not included for this finding.
          </p>
        )}
      </div>

      <div className="mt-4">
        <Collapsible
          title="Why was this identified?"
          summary={`${parent1Variants.length + parent2Variants.length} parental variant${
            parent1Variants.length + parent2Variants.length === 1 ? '' : 's'
          } · ${caveats.length} caveat${caveats.length === 1 ? '' : 's'} · ${
            missingEvidence.length
          } missing evidence`}
        >
          <div className="space-y-5">
            <section>
              <h6 className="mb-2 text-sm font-semibold text-gray-900">
                Eligibility rationale
              </h6>
              <div className="flex flex-wrap items-center gap-2">
                <StatusChip className={ELIGIBILITY_CHIP_CLASSES[eligibility]}>
                  {ELIGIBILITY_LABELS[eligibility] ?? formatLabel(eligibility)}
                </StatusChip>
                <span className="font-mono text-xs text-gray-600">
                  {finding.reason_code}
                </span>
              </div>
              <p className="mt-2 break-words text-sm text-gray-800">
                {finding.reason || 'No eligibility reason was reported.'}
              </p>
            </section>

            <section className="space-y-4">
              <h6 className="text-sm font-semibold text-gray-900">
                Parental variants and evidence
              </h6>
              <VariantList title="Parent 1 variants" variants={parent1Variants} />
              <VariantList title="Parent 2 variants" variants={parent2Variants} />
            </section>

            <section className="space-y-3">
              <h6 className="text-sm font-semibold text-gray-900">
                Calculation details
              </h6>
              {calculation ? (
                <>
                  <dl className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2">
                    <div className="rounded-md border border-gray-200 bg-gray-50 p-2">
                      <dt className="text-xs font-medium text-gray-600">
                        Parent 1 genotype
                      </dt>
                      <dd>{calculation.parent1_genotype ?? 'unknown'}</dd>
                    </div>
                    <div className="rounded-md border border-gray-200 bg-gray-50 p-2">
                      <dt className="text-xs font-medium text-gray-600">
                        Parent 2 genotype
                      </dt>
                      <dd>{calculation.parent2_genotype ?? 'unknown'}</dd>
                    </div>
                  </dl>

                  {genotypeProbabilities.length > 0 && (
                    <div>
                      <p className="mb-1 text-xs font-semibold text-gray-700">
                        Genotype probabilities
                      </p>
                      <dl className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
                        {genotypeProbabilities.map(([genotype, value]) => (
                          <div key={genotype} className="flex gap-2">
                            <dt className="font-medium text-gray-600">
                              {genotype}:
                            </dt>
                            <dd>{formatProbability(value)}</dd>
                          </div>
                        ))}
                      </dl>
                    </div>
                  )}

                  {byOffspringSex.length > 0 && (
                    <div>
                      <p className="mb-1 text-xs font-semibold text-gray-700">
                        By offspring sex
                      </p>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        {byOffspringSex.map(([sex, values]) => (
                          <div
                            key={sex}
                            className="rounded-md border border-gray-200 bg-gray-50 p-3"
                          >
                            <p className="mb-1 text-xs font-semibold text-gray-800">
                              {sex}
                            </p>
                            <dl className="space-y-0.5 text-sm">
                              {Object.entries(values).map(([key, value]) => (
                                <div key={key} className="flex gap-2">
                                  <dt className="font-medium text-gray-600">
                                    {key}:
                                  </dt>
                                  <dd>{formatProbability(value)}</dd>
                                </div>
                              ))}
                            </dl>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div>
                    <p className="mb-1 text-xs font-semibold text-gray-700">
                      Assumptions
                    </p>
                    <BulletList items={assumptions} />
                  </div>
                  <div>
                    <p className="mb-1 text-xs font-semibold text-gray-700">
                      Calculation trace
                    </p>
                    <BulletList items={trace} />
                  </div>
                </>
              ) : (
                <p className="text-sm text-gray-500">
                  No calculation detail was reported.
                </p>
              )}
            </section>

            <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div>
                <h6 className="mb-1 text-sm font-semibold text-gray-900">
                  Caveats
                </h6>
                <BulletList items={caveats} />
              </div>
              <div>
                <h6 className="mb-1 text-sm font-semibold text-gray-900">
                  Missing evidence
                </h6>
                <BulletList items={missingEvidence} />
              </div>
            </section>

            <section>
              <h6 className="mb-1 text-sm font-semibold text-gray-900">
                Family-history context
              </h6>
              <p className="mb-2 text-xs text-gray-600">
                Family history supports this finding:{' '}
                {finding.family_history_supports === true
                  ? 'Yes'
                  : finding.family_history_supports === false
                    ? 'No'
                    : 'not reported'}
              </p>
              <FamilyContextList items={familyContext} />
            </section>

            <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div>
                <h6 className="mb-1 text-sm font-semibold text-gray-900">
                  Consanguinity notes
                </h6>
                <BulletList items={consanguinityContext} />
              </div>
              <div>
                <h6 className="mb-1 text-sm font-semibold text-gray-900">
                  ROH notes
                </h6>
                <BulletList items={rohContext} />
              </div>
            </section>

            <p className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 p-3 text-xs text-sky-950">
              <Icon name="info" className="text-base text-sky-700" />
              Model-based estimates are shown separately below and are not part
              of this calculation.
            </p>
          </div>
        </Collapsible>
      </div>
    </article>
  );
}
