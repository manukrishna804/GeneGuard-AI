import { useId, useState } from 'react';
import type {
  AssessmentFormValues,
  FamilyHistoryFormEntry,
  FieldErrors,
  PreviousChildFormEntry,
} from '../../types/consanguinity';
import { CONFIRMED_OPTIONS } from './format';
import { Collapsible, FieldError, SelectInput, TextInput } from './ui';
import { previewGeneInput, removeGeneFromInput } from './validation';
const EMPTY_RELATIVE: FamilyHistoryFormEntry = {
  relationship: '',
  condition: '',
  gene: '',
  genetically_confirmed: 'unknown',
};
function hasOptionalError(errors: FieldErrors): boolean {
  return Object.keys(errors).some(
    (key) =>
      key === 'parent1TestedNegativeGenes' ||
      key === 'parent2TestedNegativeGenes' ||
      key === 'population' ||
      key === 'familyHistory' ||
      key === 'previousChild' ||
      key.startsWith('familyHistory.') ||
      key.startsWith('previousChild.'),
  );
}
export default function OptionalInfo({
  form,
  errors,
  populationEnabled,
  disabled,
  onFormChange,
}: {
  form: AssessmentFormValues;
  errors: FieldErrors;
  populationEnabled: boolean;
  disabled: boolean;
  onFormChange: (patch: Partial<AssessmentFormValues>) => void;
}) {
  const [userOpen, setUserOpen] = useState(false);
  const fieldsetId = useId();
  const open = userOpen || hasOptionalError(errors);
  const relativesErrorId = useId();
  const updateRelative = (
    index: number,
    patch: Partial<FamilyHistoryFormEntry>,
  ) => {
    onFormChange({
      familyHistory: form.familyHistory.map((entry, entryIndex) =>
        entryIndex === index ? { ...entry, ...patch } : entry,
      ),
    });
  };
  const addRelative = () => {
    onFormChange({
      familyHistory: [...form.familyHistory, { ...EMPTY_RELATIVE }],
    });
  };
  const removeRelative = (index: number) => {
    onFormChange({
      familyHistory: form.familyHistory.filter(
        (_, entryIndex) => entryIndex !== index,
      ),
    });
  };
  const updatePreviousChild = (patch: Partial<PreviousChildFormEntry>) => {
    onFormChange({
      previousChild: { ...form.previousChild, ...patch },
    });
  };
  return (
    <Collapsible
      title="Additional clinical information (optional)"
      summary={
        hasOptionalError(errors) ? 'Some fields need attention' : undefined
      }
      expanded={open}
      onToggle={() => setUserOpen((value) => !value)}
    >
      <div className="space-y-5">
        <section aria-labelledby={`${fieldsetId}-negative`}>
          <h4
            id={`${fieldsetId}-negative`}
            className="mb-1 text-sm font-semibold text-gray-900"
          >
            Tested-negative genes
          </h4>
          <p className="mb-2 text-xs text-gray-600">
            Report genes with a negative test result supplied by the family.
            Absence from a VCF is not a negative test result.
          </p>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {(
              [
                ['Parent 1', 'parent1TestedNegativeGenes'],
                ['Parent 2', 'parent2TestedNegativeGenes'],
              ] as const
            ).map(([label, key]) => {
              const value = form[key];
              const genes = previewGeneInput(value);
              const patchFor = (next: string): Partial<AssessmentFormValues> =>
                key === 'parent1TestedNegativeGenes'
                  ? { parent1TestedNegativeGenes: next }
                  : { parent2TestedNegativeGenes: next };
              return (
                <div key={key}>
                  <TextInput
                    label={`${label} tested-negative genes`}
                    value={value}
                    onChange={(next) => onFormChange(patchFor(next))}
                    hint="Gene symbols separated by commas, spaces, or semicolons."
                    error={errors[key]}
                    disabled={disabled}
                  />
                  {genes.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1.5" aria-label={`${label} negative test gene chips`}>
                      {genes.map((gene) => (
                        <span
                          key={gene}
                          className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs text-amber-950"
                        >
                          {gene}
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() =>
                              onFormChange(
                                patchFor(removeGeneFromInput(value, gene)),
                              )
                            }
                            aria-label={`Remove ${gene} from ${label} tested-negative genes`}
                            className="rounded px-0.5 leading-none text-amber-800 hover:text-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-60"
                          >
                            ✕
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
        <section aria-labelledby={`${fieldsetId}-child`}>
          <h4
            id={`${fieldsetId}-child`}
            className="mb-2 text-sm font-semibold text-gray-900"
          >
            Previous affected child
          </h4>
          <label className="flex items-center gap-2 text-sm font-medium text-gray-900">
            <input
              type="checkbox"
              checked={form.previousChild.enabled}
              disabled={disabled}
              onChange={(event) =>
                updatePreviousChild({ enabled: event.target.checked })
              }
              className="h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
            />
            Report a previous affected child
          </label>
          {errors.previousChild && (
            <FieldError message={errors.previousChild} />
          )}
          {form.previousChild.enabled && (
            <div className="mt-3 grid grid-cols-1 gap-3 rounded-lg border border-gray-200 bg-gray-50 p-3 md:grid-cols-3">
              <TextInput
                label="Condition"
                value={form.previousChild.condition}
                onChange={(value) =>
                  updatePreviousChild({ condition: value })
                }
                maxLength={200}
                error={errors['previousChild.condition']}
                disabled={disabled}
              />
              <TextInput
                label="Gene (optional)"
                value={form.previousChild.gene}
                onChange={(value) => updatePreviousChild({ gene: value })}
                maxLength={200}
                error={errors['previousChild.gene']}
                disabled={disabled}
              />
              <SelectInput
                label="Genetically confirmed"
                value={form.previousChild.genetically_confirmed}
                options={CONFIRMED_OPTIONS}
                onChange={(value) =>
                  updatePreviousChild({ genetically_confirmed: value })
                }
                disabled={disabled}
              />
            </div>
          )}
        </section>
        <section aria-labelledby={`${fieldsetId}-relatives`}>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h4
              id={`${fieldsetId}-relatives`}
              className="text-sm font-semibold text-gray-900"
            >
              Affected relatives
            </h4>
            <button
              type="button"
              onClick={addRelative}
              disabled={disabled || form.familyHistory.length >= 200}
              className="inline-flex items-center gap-1 rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
            >
              Add affected relative
            </button>
          </div>
          {errors.familyHistory && (
            <div id={relativesErrorId}>
              <FieldError message={errors.familyHistory} />
            </div>
          )}
          {form.familyHistory.length === 0 && (
            <p className="text-xs text-gray-600">
              No affected relatives have been added.
            </p>
          )}
          {form.familyHistory.length > 0 && (
            <ol className="space-y-3">
              {form.familyHistory.map((entry, index) => (
                <li
                  key={index}
                  className="rounded-lg border border-gray-200 bg-gray-50 p-3"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-gray-700">
                      Affected relative {index + 1}
                    </span>
                    <button
                      type="button"
                      onClick={() => removeRelative(index)}
                      disabled={disabled}
                      className="rounded px-2 py-1 text-xs font-medium text-gray-600 hover:bg-white hover:text-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      Remove
                    </button>
                  </div>
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
                    <TextInput
                      label="Relationship"
                      value={entry.relationship}
                      onChange={(value) =>
                        updateRelative(index, { relationship: value })
                      }
                      maxLength={200}
                      required
                      error={errors[`familyHistory.${index}.relationship`]}
                      disabled={disabled}
                    />
                    <TextInput
                      label="Condition"
                      value={entry.condition}
                      onChange={(value) =>
                        updateRelative(index, { condition: value })
                      }
                      maxLength={200}
                      error={errors[`familyHistory.${index}.condition`]}
                      disabled={disabled}
                    />
                    <TextInput
                      label="Gene (optional)"
                      value={entry.gene}
                      onChange={(value) =>
                        updateRelative(index, { gene: value })
                      }
                      maxLength={200}
                      error={errors[`familyHistory.${index}.gene`]}
                      disabled={disabled}
                    />
                    <SelectInput
                      label="Genetically confirmed"
                      value={entry.genetically_confirmed}
                      options={CONFIRMED_OPTIONS}
                      onChange={(value) =>
                        updateRelative(index, {
                          genetically_confirmed: value,
                        })
                      }
                      disabled={disabled}
                    />
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
        {populationEnabled && (
          <TextInput
            label="Population (optional)"
            value={form.population}
            onChange={(value) => onFormChange({ population: value })}
            hint="Used only for model-based carrier-frequency estimates when the server has carrier frequencies configured."
            maxLength={50}
            error={errors.population}
            disabled={disabled}
          />
        )}
      </div>
    </Collapsible>
  );
}
