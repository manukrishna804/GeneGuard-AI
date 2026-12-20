import type { OffspringRiskAssessmentResponse } from '../../types/consanguinity';
import { formatLabel } from './format';
import { Icon } from './ui';

export default function InterventionsSection({
  result,
}: {
  result: OffspringRiskAssessmentResponse;
}) {
  const interventions = result.interventions ?? [];
  if (interventions.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby="interventions-heading">
      <div className="mb-4 border-b border-gray-200 pb-2">
        <h3
          id="interventions-heading"
          className="flex items-center gap-2 text-xl font-semibold text-gray-900"
        >
          <Icon name="medical_services" className="text-primary" />
          Topics to discuss with a clinical geneticist
        </h3>
      </div>

      <div className="space-y-4">
        {interventions.map((intervention, index) => (
          <article
            key={`${intervention.condition}-${index}`}
            className="rounded-xl border border-violet-200 bg-violet-50 p-5 shadow-sm"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h4 className="break-words text-base font-semibold text-violet-950">
                {intervention.condition || 'Condition not reported'}
              </h4>
              <div className="flex flex-wrap gap-2">
                <span className="rounded-full border border-violet-300 bg-white px-2.5 py-0.5 text-xs font-semibold text-violet-900">
                  {formatLabel(intervention.classification)}
                </span>
                <span className="rounded-full border border-violet-300 bg-white px-2.5 py-0.5 text-xs font-semibold text-violet-900">
                  {formatLabel(intervention.inheritance)}
                </span>
              </div>
            </div>

            <div className="mt-4">
              <h5 className="mb-2 text-sm font-semibold text-violet-950">
                Discussion options
              </h5>
              {(intervention.recommendations ?? []).length > 0 ? (
                <ul className="space-y-2">
                  {(intervention.recommendations ?? []).map(
                    (recommendation, recIndex) => (
                      <li
                        key={`${recommendation.option}-${recIndex}`}
                        className="flex items-start gap-2 rounded-lg border border-violet-200 bg-white p-3 shadow-sm"
                      >
                        <Icon
                          name="assignment_turned_in"
                          className="text-base text-violet-700"
                        />
                        <div>
                          <p className="text-sm font-semibold text-gray-900">
                            {recommendation.option}
                          </p>
                          <p className="mt-0.5 text-sm text-gray-700">
                            {recommendation.reason}
                          </p>
                        </div>
                      </li>
                    ),
                  )}
                </ul>
              ) : (
                <p className="text-sm text-violet-900">
                  No discussion options were reported for this condition.
                </p>
              )}
            </div>

            {intervention.disclaimer && (
              <p className="mt-4 text-xs text-violet-900">
                {intervention.disclaimer}
              </p>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}
