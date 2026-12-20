import type {
  BayesianEstimateModel,
  BayesianEstimateSummary,
  OffspringRiskAssessmentResponse,
} from '../../types/consanguinity';
import { SCENARIO_LABELS } from './constants';
import { formatLabel, formatProbability, formatRecordEntries } from './format';
import { KeyValueList } from './FindingParts';
import { BulletList, Collapsible, Icon } from './ui';

function matchingModels(
  result: OffspringRiskAssessmentResponse,
  estimate: BayesianEstimateSummary,
): BayesianEstimateModel[] {
  const finding = (result.findings ?? []).find(
    (item) => item.finding_id === estimate.finding_id,
  );
  if (!finding) {
    return [];
  }
  return (finding.bayesian_estimates ?? []).filter(
    (model) => model.scenario === estimate.scenario,
  );
}

function modelAssumptions(models: BayesianEstimateModel[]): string[] {
  const seen = new Set<string>();
  const assumptions: string[] = [];
  for (const model of models) {
    for (const assumption of model.assumptions ?? []) {
      if (assumption.trim() && !seen.has(assumption)) {
        seen.add(assumption);
        assumptions.push(assumption);
      }
    }
  }
  return assumptions;
}

function modelLabel(model: BayesianEstimateModel | undefined): string {
  if (!model) return 'Not reported';
  return model.label || SCENARIO_LABELS[model.scenario] || model.scenario;
}

export default function ModelEstimatesPanel({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const estimates = result.estimated_risks ?? [];
  if (estimates.length === 0) {
    return null;
  }

  return (
    <aside
      aria-labelledby="model-estimates-heading"
      className="rounded-2xl border-2 border-dashed border-violet-400 bg-violet-50 p-5 shadow-sm"
    >
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <Icon name="model_training" className="text-violet-800" />
        <h3
          id="model-estimates-heading"
          className="text-xl font-semibold text-violet-950"
        >
          Model-based estimates (not part of the results above)
        </h3>
      </div>
      <p className="mb-4 text-sm text-violet-950">
        These Bayesian model estimates are annotations only. They are separate
        from eligible findings, calculations, risk counts, and recommendations
        above, and they must not be read as replacements for them.
      </p>
      {result.carrier_frequency_source && (
        <p className="mb-4 rounded-lg border border-violet-300 bg-white px-3 py-2 text-xs text-violet-950">
          Carrier-frequency source: {result.carrier_frequency_source}
        </p>
      )}

      <div className="space-y-4">
        {estimates.map((estimate, index) => {
          const models = matchingModels(result, estimate);
          const assumptions = modelAssumptions(models);
          const firstModel = models[0];
          const inputs = formatRecordEntries(firstModel?.inputs);
          const source = formatRecordEntries(firstModel?.source);
          const traces: string[] = [];
          const seenTrace = new Set<string>();
          for (const model of models) {
            for (const item of model.trace ?? []) {
              if (item.trim() && !seenTrace.has(item)) {
                seenTrace.add(item);
                traces.push(item);
              }
            }
          }

          return (
            <article
              key={`${estimate.finding_id}-${estimate.scenario}-${index}`}
              className="rounded-xl border border-violet-300 bg-white p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {estimate.gene && (
                      <span className="rounded bg-violet-100 px-2 py-0.5 font-mono text-xs font-bold text-violet-950">
                        {estimate.gene}
                      </span>
                    )}
                    <span className="rounded-full border border-violet-300 bg-violet-50 px-2.5 py-0.5 text-xs font-semibold text-violet-950">
                      {SCENARIO_LABELS[estimate.scenario] ??
                        formatLabel(estimate.scenario)}
                    </span>
                    <span className="font-mono text-[11px] text-violet-800">
                      {estimate.scenario}
                    </span>
                  </div>
                  <h4 className="mt-1 break-words text-base font-semibold text-gray-900">
                    {estimate.condition || 'Condition not reported'}
                  </h4>
                  <p className="mt-0.5 text-xs text-gray-600">
                    Finding ID: {estimate.finding_id}
                  </p>
                </div>
              </div>

              <dl className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-red-950">
                  <dt className="text-xs font-medium">Affected</dt>
                  <dd className="text-xl font-bold">
                    {formatProbability(estimate.affected_probability)}
                  </dd>
                </div>
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-950">
                  <dt className="text-xs font-medium">Carrier</dt>
                  <dd className="text-xl font-bold">
                    {formatProbability(estimate.carrier_probability)}
                  </dd>
                </div>
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-950">
                  <dt className="text-xs font-medium">Unaffected</dt>
                  <dd className="text-xl font-bold">
                    {formatProbability(estimate.unaffected_probability)}
                  </dd>
                </div>
              </dl>

              <dl className="mt-3 space-y-2 text-sm">
                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-violet-900">
                    Prior
                  </dt>
                  <dd className="break-words text-gray-900">
                    {estimate.prior_text || 'not reported'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-violet-900">
                    Source
                  </dt>
                  <dd className="break-words text-gray-900">
                    {estimate.source_text || 'not reported'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-violet-900">
                    Headline caveat
                  </dt>
                  <dd className="break-words text-gray-900">
                    {estimate.headline_caveat || 'not reported'}
                  </dd>
                </div>
              </dl>

              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-amber-950">
                  Model assumptions
                </p>
                <div className="mt-1">
                  {assumptions.length > 0 ? (
                    <BulletList items={assumptions} className="text-amber-950" />
                  ) : (
                    <p className="text-sm text-amber-950">
                      No model assumptions were included in the attached
                      finding detail. Interpret this estimate only with the
                      caveat above.
                    </p>
                  )}
                </div>
              </div>

              {(inputs.length > 0 || source.length > 0 || traces.length > 0) && (
                <div className="mt-3">
                  <Collapsible
                    title="Model inputs, source details, and trace"
                    summary={
                      models.length > 0
                        ? `Model label: ${modelLabel(firstModel)}`
                        : 'Summary only'
                    }
                  >
                    <div className="space-y-4">
                      {inputs.length > 0 && (
                        <div>
                          <h5 className="mb-1 text-xs font-semibold text-gray-700">
                            Inputs
                          </h5>
                          <KeyValueList entries={inputs} />
                        </div>
                      )}
                      {source.length > 0 && (
                        <div>
                          <h5 className="mb-1 text-xs font-semibold text-gray-700">
                            Source details
                          </h5>
                          <KeyValueList entries={source} />
                        </div>
                      )}
                      {traces.length > 0 && (
                        <div>
                          <h5 className="mb-1 text-xs font-semibold text-gray-700">
                            Model trace
                          </h5>
                          <BulletList items={traces} />
                        </div>
                      )}
                    </div>
                  </Collapsible>
                </div>
              )}
            </article>
          );
        })}
      </div>
    </aside>
  );
}
