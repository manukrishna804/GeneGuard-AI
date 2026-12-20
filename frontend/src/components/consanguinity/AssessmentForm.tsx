import type {
  AssessmentFormValues,
  ConsanguinityType,
  FamilyHistoryFormEntry,
  FieldErrors,
  ParentId,
  PreviousChildFormEntry,
} from '../../types/consanguinity';
import AdvancedOptions from './AdvancedOptions';
import {
  Fieldset,
  SelectField,
  TextAreaField,
  TextField,
} from './FormControls';
import FamilyHistoryEditor from './FamilyHistoryEditor';
import GeneListInput from './GeneListInput';
import PreviousChildrenEditor from './PreviousChildrenEditor';
import VcfUploadField from './VcfUploadField';
import { RELATIONSHIP_OPTIONS, SEX_OPTIONS } from './constants';
import { Icon } from './ui';
import {
  MAX_POPULATION_LENGTH,
  MAX_RELATIONSHIP_NOTES_LENGTH,
} from './validation';

export default function AssessmentForm({
  form,
  files,
  errors,
  maxVcfMb,
  loading,
  onFormChange,
  onFamilyHistoryChange,
  onPreviousChildrenChange,
  onFileChange,
  onSubmit,
  onCancel,
}: {
  form: AssessmentFormValues;
  files: { parent1: File | null; parent2: File | null };
  errors: FieldErrors;
  maxVcfMb: number;
  loading: boolean;
  onFormChange: (patch: Partial<AssessmentFormValues>) => void;
  onFamilyHistoryChange: (entries: FamilyHistoryFormEntry[]) => void;
  onPreviousChildrenChange: (entries: PreviousChildFormEntry[]) => void;
  onFileChange: (parent: ParentId, file: File | null) => void;
  onSubmit: () => void;
  onCancel: () => void;
}) {
  const isOther = form.relationship === 'other';

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
      className="space-y-6"
    >
      {/* 1. Parental genetic data */}
      <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
        <h2 className="mb-1 flex items-center gap-2 text-lg font-semibold text-gray-900">
          <Icon name="family_history" className="text-primary" />
          1. Parental Genetic Data
        </h2>
        <p className="mb-6 text-sm text-gray-600">
          Upload one VCF file for each prospective parent. Files are processed
          by the server and are not saved in this browser or stored by this
          module.
        </p>

        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <VcfUploadField
            label="Parent 1 VCF"
            numberLabel="01"
            file={files.parent1}
            error={errors.parent1_vcf}
            maxVcfMb={maxVcfMb}
            disabled={loading}
            onFileChange={(file) => onFileChange('parent1', file)}
          />
          <VcfUploadField
            label="Parent 2 VCF"
            numberLabel="02"
            file={files.parent2}
            error={errors.parent2_vcf}
            maxVcfMb={maxVcfMb}
            disabled={loading}
            onFileChange={(file) => onFileChange('parent2', file)}
          />
        </div>

        <div className="mt-6 grid grid-cols-1 gap-6 md:grid-cols-2">
          <Fieldset legend="Parent 1 details" variant="subtle">
            <div className="space-y-4">
              <SelectField
                label="Parent 1 sex"
                value={form.parent1Sex}
                options={SEX_OPTIONS}
                disabled={loading}
                onChange={(value) => onFormChange({ parent1Sex: value })}
                helper="Used to assign maternal and paternal roles for X-linked and mitochondrial findings. Unknown sex may make those findings not calculable."
              />
              <GeneListInput
                label="Parent 1 tested-negative genes"
                value={form.parent1TestedNegativeGenes}
                error={errors.parent1TestedNegativeGenes}
                disabled={loading}
                onChange={(value) =>
                  onFormChange({ parent1TestedNegativeGenes: value })
                }
              />
            </div>
          </Fieldset>

          <Fieldset legend="Parent 2 details" variant="subtle">
            <div className="space-y-4">
              <SelectField
                label="Parent 2 sex"
                value={form.parent2Sex}
                options={SEX_OPTIONS}
                disabled={loading}
                onChange={(value) => onFormChange({ parent2Sex: value })}
                helper="Used to assign maternal and paternal roles for X-linked and mitochondrial findings. Unknown sex may make those findings not calculable."
              />
              <GeneListInput
                label="Parent 2 tested-negative genes"
                value={form.parent2TestedNegativeGenes}
                error={errors.parent2TestedNegativeGenes}
                disabled={loading}
                onChange={(value) =>
                  onFormChange({ parent2TestedNegativeGenes: value })
                }
              />
            </div>
          </Fieldset>
        </div>
      </section>

      {/* 2. Relationship and population context */}
      <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
        <h2 className="mb-1 flex items-center gap-2 text-lg font-semibold text-gray-900">
          <Icon name="diversity_1" className="text-primary" />
          2. Family &amp; Consanguinity Context
        </h2>
        <p className="mb-6 text-sm text-gray-600">
          Report the biological relationship between the parents. Relationship
          information provides context and does not replace genetic variant
          evidence.
        </p>

        <div className="space-y-5">
          <div className="max-w-xl">
            <SelectField
              label="Relationship between parents"
              value={form.relationship}
              options={RELATIONSHIP_OPTIONS}
              disabled={loading}
              onChange={(value) =>
                onFormChange({ relationship: value as ConsanguinityType })
              }
            />
          </div>

          {isOther && (
            <div className="grid max-w-3xl grid-cols-1 gap-4 rounded-lg border border-sky-200 bg-sky-50 p-4 md:grid-cols-2">
              <TextField
                label="Reported inbreeding coefficient (optional)"
                type="number"
                inputMode="decimal"
                min={0}
                max={0.5}
                step="any"
                value={form.userInbreedingCoefficient}
                disabled={loading}
                error={errors.userInbreedingCoefficient}
                onChange={(value) =>
                  onFormChange({ userInbreedingCoefficient: value })
                }
                helper="Optional, from 0 to 0.5. Used only when the relationship is Other."
              />
              <TextAreaField
                label="Relationship notes (optional)"
                value={form.relationshipNotes}
                disabled={loading}
                error={errors.relationshipNotes}
                maxLength={MAX_RELATIONSHIP_NOTES_LENGTH}
                onChange={(value) =>
                  onFormChange({ relationshipNotes: value })
                }
                placeholder="Briefly describe the reported relationship"
                helper="Up to 200 characters. Used only when the relationship is Other."
              />
            </div>
          )}

          <div className="max-w-xl">
            <TextField
              label="Population (optional)"
              value={form.population}
              disabled={loading}
              error={errors.population}
              maxLength={MAX_POPULATION_LENGTH}
              onChange={(value) => onFormChange({ population: value })}
              placeholder="e.g. Finnish"
              helper="Optional. Used only for model-based estimates when a carrier-frequency file is configured."
            />
            <p className="mt-1 text-xs text-gray-600">
              Up to {MAX_POPULATION_LENGTH} characters using letters, digits,
              spaces, hyphens, or underscores. No population is auto-selected.
            </p>
          </div>
        </div>
      </section>

      {/* 3. Family history and previous children */}
      <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
        <h2 className="mb-1 flex items-center gap-2 text-lg font-semibold text-gray-900">
          <Icon name="history_edu" className="text-primary" />
          3. Family History &amp; Previous Children (Optional)
        </h2>
        <p className="mb-6 text-sm text-gray-600">
          Add affected relatives and any previous children or pregnancies
          relevant to inherited-condition assessment.
        </p>
        <div className="space-y-6">
          <FamilyHistoryEditor
            entries={form.familyHistory}
            errors={errors}
            disabled={loading}
            onChange={onFamilyHistoryChange}
          />
          <PreviousChildrenEditor
            entries={form.previousChildren}
            errors={errors}
            disabled={loading}
            onChange={onPreviousChildrenChange}
          />
        </div>
      </section>

      {/* 4. Advanced options */}
      <AdvancedOptions
        values={form}
        errors={errors}
        disabled={loading}
        onChange={onFormChange}
      />

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-primary px-8 py-3 font-medium text-white shadow-sm transition-colors hover:bg-[#005049] focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Icon
            name={loading ? 'autorenew' : 'science'}
            className={loading ? 'animate-spin' : ''}
          />
          {loading ? 'Analyzing…' : 'Analyze Genetic Risk'}
        </button>
        {loading && (
          <button
            type="button"
            onClick={onCancel}
            className="inline-flex items-center gap-2 rounded-xl border border-gray-300 bg-white px-5 py-3 text-sm font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Icon name="close" />
            Cancel assessment
          </button>
        )}
        <p className="text-xs text-gray-600" role="status" aria-live="polite">
          {loading
            ? 'Uploading VCF files and running the assessment. You can cancel the request.'
            : 'Results are for research and decision support only, not diagnosis.'}
        </p>
      </div>
    </form>
  );
}
