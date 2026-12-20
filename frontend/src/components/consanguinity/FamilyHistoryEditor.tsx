import { useId, useState } from 'react';
import type {
  FamilyHistoryFormEntry,
  FieldErrors,
} from '../../types/consanguinity';
import {
  CONFIRMED_OPTIONS,
  HEALTH_STATUS_OPTIONS,
  OF_PARENT_OPTIONS,
  SEX_OPTIONS,
  SIDE_OPTIONS,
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
  MAX_AFFECTED_RELATIVES,
  MAX_FAMILY_TEXT_LENGTH,
} from './validation';

const RELATIONSHIP_SUGGESTIONS = [
  'mother',
  'father',
  'sibling',
  'half_sibling',
  'child',
  'maternal_grandparent',
  'paternal_grandparent',
  'maternal_aunt_uncle',
  'paternal_aunt_uncle',
  'cousin',
  'other',
];

function createEmptyEntry(): FamilyHistoryFormEntry {
  return {
    relationship: '',
    sex: 'unknown',
    health_status: 'unknown',
    condition: '',
    known_variant: '',
    inheritance_pattern: '',
    notes: '',
    side: 'unspecified',
    of_parent: 'unspecified',
    gene: '',
    variant: '',
    genetically_confirmed: 'unknown',
  };
}

export default function FamilyHistoryEditor({
  entries,
  errors,
  disabled = false,
  onChange,
}: {
  entries: FamilyHistoryFormEntry[];
  errors: FieldErrors;
  disabled?: boolean;
  onChange: (entries: FamilyHistoryFormEntry[]) => void;
}) {
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const datalistId = useId();
  const atCap = entries.length >= MAX_AFFECTED_RELATIVES;

  const updateEntry = (
    index: number,
    patch: Partial<FamilyHistoryFormEntry>,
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
    const next = [...entries, createEmptyEntry()];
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

  const editingEntry =
    editingIndex !== null && editingIndex < entries.length
      ? entries[editingIndex]
      : null;

  return (
    <Fieldset legend="Affected relatives (family history)">
      <datalist id={datalistId}>
        {RELATIONSHIP_SUGGESTIONS.map((item) => (
          <option key={item} value={item} />
        ))}
      </datalist>

      <p className="mb-3 text-sm text-gray-600">
        Add relatives reported to be affected by a genetic condition. Entries
        are sent as structured family-history records. Text fields are limited
        to {MAX_FAMILY_TEXT_LENGTH} characters and up to{' '}
        {MAX_AFFECTED_RELATIVES} entries are allowed.
      </p>
      <p className="mb-3 text-xs text-gray-600" aria-live="polite">
        {entries.length} of {MAX_AFFECTED_RELATIVES} relative entries added.
      </p>

      {errors.familyHistory && (
        <FieldError message={errors.familyHistory} />
      )}

      {entries.length > 0 && (
        <ul className="mb-4 space-y-2">
          {entries.map((entry, index) => {
            const isEditing = editingIndex === index;
            const entryErrors = Object.entries(errors).filter(([key]) =>
              key.startsWith(`familyHistory.${index}.`),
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
                        Relative entry {index + 1}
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
                      <TextField
                        label="Relationship to parent"
                        value={entry.relationship}
                        onChange={(value) =>
                          updateEntry(index, { relationship: value })
                        }
                        error={errors[`familyHistory.${index}.relationship`]}
                        placeholder="e.g. sibling, child, cousin"
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        list={datalistId}
                        disabled={disabled}
                        required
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
                        label="Health status"
                        value={entry.health_status}
                        options={HEALTH_STATUS_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, { health_status: value })
                        }
                        disabled={disabled}
                        helper="Only affected, unaffected, or unknown are accepted for relatives."
                      />
                      <SelectField
                        label="Family side"
                        value={entry.side}
                        options={SIDE_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, { side: value })
                        }
                        disabled={disabled}
                      />
                      <SelectField
                        label="Of parent"
                        value={entry.of_parent}
                        options={OF_PARENT_OPTIONS}
                        onChange={(value) =>
                          updateEntry(index, { of_parent: value })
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
                        helper="Whether the reported condition or variant was confirmed by genetic testing."
                      />
                      <TextField
                        label="Condition"
                        value={entry.condition}
                        onChange={(value) =>
                          updateEntry(index, { condition: value })
                        }
                        error={errors[`familyHistory.${index}.condition`]}
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                        placeholder="e.g. Cystic fibrosis"
                      />
                      <TextField
                        label="Known variant"
                        value={entry.known_variant}
                        onChange={(value) =>
                          updateEntry(index, { known_variant: value })
                        }
                        error={errors[`familyHistory.${index}.known_variant`]}
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                      />
                      <TextField
                        label="Inheritance pattern"
                        value={entry.inheritance_pattern}
                        onChange={(value) =>
                          updateEntry(index, {
                            inheritance_pattern: value,
                          })
                        }
                        error={
                          errors[`familyHistory.${index}.inheritance_pattern`]
                        }
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                        placeholder="e.g. autosomal recessive"
                      />
                      <TextField
                        label="Gene"
                        value={entry.gene}
                        onChange={(value) =>
                          updateEntry(index, { gene: value })
                        }
                        error={errors[`familyHistory.${index}.gene`]}
                        maxLength={MAX_FAMILY_TEXT_LENGTH}
                        disabled={disabled}
                        placeholder="e.g. CFTR"
                      />
                      <TextField
                        label="Variant"
                        value={entry.variant}
                        onChange={(value) =>
                          updateEntry(index, { variant: value })
                        }
                        error={errors[`familyHistory.${index}.variant`]}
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
                          error={errors[`familyHistory.${index}.notes`]}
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
                        {entry.relationship.trim() || 'Relationship not entered'}
                        <span className="ml-2 text-xs font-normal text-gray-600">
                          {entry.sex}, {entry.health_status}
                          {entry.genetically_confirmed !== 'unknown'
                            ? `, genetically confirmed: ${entry.genetically_confirmed}`
                            : ''}
                        </span>
                      </h4>
                      <p className="mt-1 break-words text-xs text-gray-600">
                        {[
                          entry.condition.trim() && `Condition: ${entry.condition.trim()}`,
                          entry.gene.trim() && `Gene: ${entry.gene.trim()}`,
                          entry.variant.trim() && `Variant: ${entry.variant.trim()}`,
                          entry.known_variant.trim() &&
                            `Known variant: ${entry.known_variant.trim()}`,
                          entry.side !== 'unspecified' && `Side: ${entry.side}`,
                          entry.of_parent !== 'unspecified' &&
                            `Of parent: ${entry.of_parent}`,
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
                        aria-label={`Edit relative entry ${index + 1}`}
                        className="rounded-md p-1.5 text-primary hover:bg-primary/5 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
                      >
                        <Icon name="edit" className="text-lg" />
                      </button>
                      <button
                        type="button"
                        onClick={() => removeEntry(index)}
                        disabled={disabled}
                        aria-label={`Remove relative entry ${index + 1}`}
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
        Add affected relative
      </button>
      {editingEntry && (
        <span className="ml-3 text-xs text-gray-600">
          Editing relative entry {(editingIndex ?? 0) + 1}.
        </span>
      )}
    </Fieldset>
  );
}
