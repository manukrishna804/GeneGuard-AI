import { useId, useRef } from 'react';
import type { ReactNode } from 'react';
import type {
  AssessmentFormValues,
  FieldErrors,
  ParentId,
} from '../../types/consanguinity';
import {
  PARENT_LABELS,
  RELATIONSHIP_OPTIONS,
  SEX_OPTIONS,
  formatFileSize,
} from './format';
import { Icon, SelectInput, TextInput } from './ui';
import type { VcfFilePair } from './validation';
function VcfCard({
  parent,
  file,
  error,
  maxVcfMb,
  form,
  disabled,
  onFileChange,
  onFormChange,
}: {
  parent: ParentId;
  file: File | null;
  error?: string;
  maxVcfMb: number;
  form: AssessmentFormValues;
  disabled: boolean;
  onFileChange: (parent: ParentId, file: File | null) => void;
  onFormChange: (patch: Partial<AssessmentFormValues>) => void;
}) {
  const inputId = useId();
  const helpId = useId();
  const errorId = useId();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const label = PARENT_LABELS[parent];
  const sexValue = parent === 'parent1' ? form.parent1Sex : form.parent2Sex;
  return (
    <fieldset className="rounded-lg border border-gray-200 bg-white p-4">
      <legend className="px-1 text-sm font-semibold text-gray-900">
        {label} VCF
      </legend>
      <div className="space-y-3">
        {file && (
          <div className="flex items-start justify-between gap-2 rounded-md border border-gray-200 bg-gray-50 px-3 py-2">
            <div className="min-w-0">
              <p className="break-all text-sm font-medium text-gray-900">
                {file.name}
              </p>
              <p className="text-xs text-gray-600">{formatFileSize(file.size)}</p>
            </div>
            <button
              type="button"
              disabled={disabled}
              onClick={() => {
                if (inputRef.current) {
                  inputRef.current.value = '';
                }
                onFileChange(parent, null);
              }}
              className="rounded px-2 py-1 text-xs font-medium text-gray-600 hover:bg-white hover:text-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
            >
              Remove
            </button>
          </div>
        )}
        <div>
          <label
            htmlFor={inputId}
            className={`flex cursor-pointer items-center justify-center gap-2 rounded-lg border border-dashed bg-gray-50 px-3 py-3 text-sm font-medium text-primary hover:bg-gray-100 focus-within:ring-2 focus-within:ring-primary ${
              error ? 'border-red-400' : 'border-gray-300'
            } ${disabled ? 'cursor-not-allowed opacity-60' : ''}`}
          >
            <Icon name="upload_file" className="text-lg text-gray-500" />
            {file ? 'Choose a different VCF' : `Choose ${label} VCF`}
          </label>
          <input
            ref={inputRef}
            id={inputId}
            type="file"
            accept=".vcf,.vcf.gz"
            className="sr-only"
            disabled={disabled}
            aria-invalid={error ? true : undefined}
            aria-describedby={`${helpId}${error ? ` ${errorId}` : ''}`}
            onChange={(event) => {
              const selected = event.target.files?.[0] ?? null;
              event.target.value = '';
              onFileChange(parent, selected);
            }}
          />
          <p id={helpId} className="mt-1 text-xs text-gray-600">
            .vcf or .vcf.gz, up to {maxVcfMb} MB.
          </p>
          {error && (
            <p
              id={errorId}
              role="alert"
              className="mt-1 flex items-start gap-1 text-xs font-medium text-red-700"
            >
              <Icon name="error" className="text-sm" />
              <span>{error}</span>
            </p>
          )}
        </div>
        <SelectInput
          label={`${label} sex (optional)`}
          value={sexValue}
          options={SEX_OPTIONS}
          onChange={(value) =>
            onFormChange(
              parent === 'parent1'
                ? { parent1Sex: value }
                : { parent2Sex: value },
            )
          }
          hint="needed for X-linked conditions"
          disabled={disabled}
        />
      </div>
    </fieldset>
  );
}
export default function UploadForm({
  form,
  files,
  errors,
  maxVcfMb,
  loading,
  submitError,
  retryable,
  notice,
  onFormChange,
  onFileChange,
  onSubmit,
  onRetry,
  onCancel,
  children,
}: {
  form: AssessmentFormValues;
  files: VcfFilePair;
  errors: FieldErrors;
  maxVcfMb: number;
  loading: boolean;
  submitError: string;
  retryable: boolean;
  notice: string;
  onFormChange: (patch: Partial<AssessmentFormValues>) => void;
  onFileChange: (parent: ParentId, file: File | null) => void;
  onSubmit: () => void;
  onRetry: () => void;
  onCancel: () => void;
  children?: ReactNode;
}) {
  return (
    <section
      aria-labelledby="upload-heading"
      className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
    >
      <h2 id="upload-heading" className="text-lg font-semibold text-gray-900">
        Parental VCF files
      </h2>
      <form
        className="mt-4 space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
        noValidate
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <VcfCard
            parent="parent1"
            file={files.parent1}
            error={errors.parent1_vcf}
            maxVcfMb={maxVcfMb}
            form={form}
            disabled={loading}
            onFileChange={onFileChange}
            onFormChange={onFormChange}
          />
          <VcfCard
            parent="parent2"
            file={files.parent2}
            error={errors.parent2_vcf}
            maxVcfMb={maxVcfMb}
            form={form}
            disabled={loading}
            onFileChange={onFileChange}
            onFormChange={onFormChange}
          />
        </div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <SelectInput
            label="Relationship between parents"
            value={form.relationship}
            options={RELATIONSHIP_OPTIONS}
            onChange={(value) => onFormChange({ relationship: value })}
            disabled={loading}
            required
          />
          {form.relationship === 'other' && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <TextInput
                label="Inbreeding coefficient (optional)"
                value={form.userInbreedingCoefficient}
                onChange={(value) =>
                  onFormChange({ userInbreedingCoefficient: value })
                }
                hint="0 to 0.5."
                inputMode="decimal"
                error={errors.userInbreedingCoefficient}
                disabled={loading}
              />
              <TextInput
                label="Relationship notes (optional)"
                value={form.relationshipNotes}
                onChange={(value) =>
                  onFormChange({ relationshipNotes: value })
                }
                maxLength={200}
                error={errors.relationshipNotes}
                disabled={loading}
              />
            </div>
          )}
        </div>
        {children}
        {submitError && (
          <div
            role="alert"
            className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
          >
            <div className="flex min-w-0 items-start gap-2">
              <Icon name="error" className="text-base text-red-600" />
              <p className="break-words">{submitError}</p>
            </div>
            {retryable && !loading && (
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex items-center gap-1 rounded-lg border border-red-300 bg-white px-2.5 py-1.5 text-xs font-medium text-red-800 hover:bg-red-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600"
              >
                <Icon name="refresh" className="text-sm" />
                Retry
              </button>
            )}
          </div>
        )}
        <div aria-live="polite" role="status">
          {notice && (
            <p className="rounded-lg border border-gray-300 bg-gray-50 p-3 text-sm text-gray-800">
              {notice}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="submit"
            disabled={loading}
            aria-busy={loading || undefined}
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white hover:bg-primary/90 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading && (
              <Icon name="autorenew" className="animate-spin text-base" />
            )}
            {loading ? 'Analyzing…' : 'Analyze'}
          </button>
          {loading && (
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
            >
              Cancel
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
