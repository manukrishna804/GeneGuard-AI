import { useState } from 'react';
import type {
  FieldErrors,
  PreviousChildFormEntry,
} from '../../types/consanguinity';
import {
  CONFIRMED_OPTIONS,
  PREVIOUS_CHILD_OUTCOME_OPTIONS,
  PREVIOUS_CHILD_STATUS_OPTIONS,
  SEX_OPTIONS,
} from './constants';
import {
  FieldError,
  Fieldset,
  SelectField,
  TextAreaField,
  TextField,
} from './FormControls';
import { Icon } from './ui';
import {
  MAX_FAMILY_TEXT_LENGTH,
  MAX_PREVIOUS_CHILDREN,
} from './validation';

function createEmptyChild(): PreviousChildFormEntry {
  return {
    condition: '',
    status: 'unknown',
    outcome: 'unknown',
    sex: 'unknown',
    known_variant: '',
    notes: '',
    gene: '',
    variant: '',
    genetically_confirmed: 'unknown',
  };
}

export default function PreviousChildrenEditor({
  entries,
  errors,
  disabled = false,
  onChange,
}: {
  entries: PreviousChildFormEntry[];
  errors: FieldErrors;
  disabled?: boolean;
  onChange: (entries: PreviousChildFormEntry[]) => void;
}) {
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const atCap = entries.length >= MAX_PREVIOUS_CHILDREN;

  const updateEntry = (
    index: number,
    patch: Partial<PreviousChildFormEntry>,
  ) => {
    onChange(
      entries.map((entry, entryIndex) =>
        entryIndex === index ? { ...entry, ...patch } : entry,
      ),
    );
  };

  const addEntry = () => {
    if (atCap || disabled) {
      return;
    }
    const next = [...entries, createEmptyChild()];
    onChange(next);
    setEditingIndex(next.length - 1);
  };

  const removeEntry = (index: number) => {
    const next = entries.filter((_, entryIndex) => entryIndex !== index);
    onChange(next);
    setEditingIndex((current) => {
      if (current === null) return null;
      if (current === index) return null;
      return current > index ? current - 1 : current;
    });
  };

  return (
    <Fieldset legend="Previous children / pregnancies (optional)">
      <p className="mb-3 text-sm text-gray-600">
        Add information about previous children or pregnancies relevant to
        inherited-condition assessment. Set the child status to &quot;affected&quot;
        when the child was affected. Text fields are limited to{' '}
        {MAX_FAMILY_TEXT_LENGTH} characters and up to {MAX_PREVIOUS_CHILDREN}{' '}
        entries are allowed.
      </p>
      <p className="mb-3 text-xs text-gray-600" aria-live="polite">
        {entries.length} of {MAX_PREVIOUS_CHILDREN} previous-child entries added.
      </p>

      {errors.previousChildren && (
        <FieldError message={errors.previousChildren} />
      )}

      {entries.length > 0 && (
        <ul className="mb-4 space-y-2">
          {entries.map((entry, index) => {
            const isEditing = editingIndex === index;
            const entryErrors = Object.entries(errors).filter(([key]) =>
              key.startsWith(`previousChildren.${index}.`),
            );
            return (
              <li
                key={index}
                className="rounded-lg border border-gray-200 bg-white p-3"
              >
                {isEditing ? (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="text-sm font-semibold text-gray-900">
                        Previous child entry {index + 1}
                      </h4>
                      <button
                        type="button"
                        onClick={() => setEditingIndex(null)}
                        disabled={disabled}
                        className="rounded-md border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
                      >
                        Done editing
                      </button>
                    </div>

                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                      <SelectField
                        label="Child status"
                        value={entry.status}
                        options={PREVIOUS_CHILD_STATUS_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, { status: value })
                        }
                        disabled={disabled}
                        helper="Affected status is derived from this selection."
                      />
                      <SelectField
                        label="Pregnancy outcome"
                        value={entry.outcome}
                        options={PREVIOUS_CHILD_OUTCOME_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, { outcome: value })
                        }
                        disabled={disabled}
                      />
                      <SelectField
                        label="Sex"
                        value={entry.sex}
                        options={SEX_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, { sex: value })
                        }
                        disabled={disabled}
                      />
                      <SelectField
                        label="Genetically confirmed"
                        value={entry.genetically_confirmed}
                        options={CONFIRMED_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, {
                            genetically_confirmed: value,
                          })
                        }
                        disabled={disabled}
                      />
                      <TextField
                        label="Condition"
                        value={entry.condition}
                        onChange={(value) =>
                          updateEntry(index, { condition: value })
                        }
                        error={errors[`previousChildren.${index}.condition`]}
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                      />
                      <TextField
                        label="Known variant"
                        value={entry.known_variant}
                        onChange={(value) =>
                          updateEntry(index, { known_variant: value })
                        }
                        error={
                          errors[`previousChildren.${index}.known_variant`]
                        }
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                      />
                      <TextField
                        label="Gene"
                        value={entry.gene}
                        onChange={(value) =>
                          updateEntry(index, { gene: value })
                        }
                        error={errors[`previousChildren.${index}.gene`]}
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                      />
                      <TextField
                        label="Variant"
                        value={entry.variant}
                        onChange={(value) =>
                          updateEntry(index, { variant: value })
                        }
                        error={errors[`previousChildren.${index}.variant`]}
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                      />
                      <div className="md:col-span-2">
                        <TextAreaField
                          label="Notes"
                          value={entry.notes}
                          onChange={(value) =>
                            updateEntry(index, { notes: value })
                          }
                          error={errors[`previousChildren.${index}.notes`]}
                          maxLength={MAX_FAMILY_TEXT_LENGTH}
                          disabled={disabled}
                        />
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h4 className="break-words text-sm font-semibold text-gray-900">
                        Previous child {index + 1}: {entry.status}
                        <span className="ml-2 text-xs font-normal text-gray-600">
                          {entry.outcome}, {entry.sex}
                          {entry.genetically_confirmed !== 'unknown'
                            ? `, genetically confirmed: ${entry.genetically_confirmed}`
                            : ''}
                        </span>
                      </h4>
                      <p className="mt-1 break-words text-xs text-gray-600">
                        {[
                          entry.condition.trim() &&
                            `Condition: ${entry.condition.trim()}`,
                          entry.gene.trim() && `Gene: ${entry.gene.trim()}`,
                          entry.variant.trim() &&
                            `Variant: ${entry.variant.trim()}`,
                          entry.known_variant.trim() &&
                            `Known variant: ${entry.known_variant.trim()}`,
                        ]
                          .filter(Boolean)
                          .join(' · ') || 'No additional details entered.'}
                      </p>
                      {entryErrors.length > 0 && (
                        <div className="mt-2 space-y-1">
                          {entryErrors.map(([key, message]) => (
                            <FieldError key={key} message={message} />
                          ))}
                        </div>
                      )}
                    </div>
                    <div className="flex shrink-0 gap-1">
                      <button
                        type="button"
                        onClick={() => setEditingIndex(index)}
                        disabled={disabled}
                        aria-label={`Edit previous child entry ${index + 1}`}
                        className="rounded-md p-1.5 text-primary hover:bg-primary/5 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
                      >
                        <Icon name="edit" className="text-lg" />
                      </button>
                      <button
                        type="button"
                        onClick={() => removeEntry(index)}
                        disabled={disabled}
                        aria-label={`Remove previous child entry ${index + 1}`}
                        className="rounded-md p-1.5 text-gray-600 hover:bg-red-50 hover:text-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600 disabled:opacity-50"
                      >
                        <Icon name="delete" className="text-lg" />
                      </button>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <button
        type="button"
        onClick={addEntry}
        disabled={atCap || disabled}
        className="inline-flex items-center gap-1.5 rounded-lg border border-primary px-3 py-2 text-sm font-medium text-primary hover:bg-primary/5 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-50"
      >
        <Icon name="add" className="text-lg" />
        Add previous child
      </button>
    </Fieldset>
  );
}
