import { useEffect, useRef } from 'react';
import type {
  AssessmentFormValues,
  FieldErrors,
} from '../../types/consanguinity';
import { TextField } from './FormControls';
import { Icon } from './ui';
import {
  MAX_ROH_MIN_LENGTH_MB,
  MAX_ROH_MIN_SITES,
  MIN_ROH_MIN_LENGTH_MB,
  MIN_ROH_MIN_SITES,
} from './validation';

const ADVANCED_ERROR_KEYS = [
  'penetrance',
  'rohMinLengthMb',
  'rohMinSites',
  'minDepth',
  'minGenotypeQuality',
] as const;

function CheckboxField({
  label,
  checked,
  onChange,
  helper,
  disabled = false,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  helper?: string;
  disabled?: boolean;
}) {
  return (
    <div>
      <label className="flex items-start gap-2 text-sm font-medium text-gray-900">
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={(event) => onChange(event.target.checked)}
          className="mt-0.5 h-4 w-4 rounded border-gray-400 text-primary focus:ring-2 focus:ring-primary"
        />
        <span>{label}</span>
      </label>
      {helper && <p className="ml-6 mt-1 text-xs text-gray-600">{helper}</p>}
    </div>
  );
}

export default function AdvancedOptions({
  values,
  errors,
  disabled = false,
  onChange,
}: {
  values: AssessmentFormValues;
  errors: FieldErrors;
  disabled?: boolean;
  onChange: (patch: Partial<AssessmentFormValues>) => void;
}) {
  const hasErrors = ADVANCED_ERROR_KEYS.some((key) => Boolean(errors[key]));
  const detailsRef = useRef<HTMLDetailsElement | null>(null);

  useEffect(() => {
    if (hasErrors && detailsRef.current) {
      detailsRef.current.open = true;
    }
  }, [hasErrors]);

  return (
    <details
      ref={detailsRef}
      className="group rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-lg text-base font-semibold text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-2">
          <Icon name="tune" className="text-primary" />
          Advanced options
          <span className="text-xs font-normal text-gray-600">
            Optional penetrance, ROH, filtering, and sample-selection settings
          </span>
        </span>
        <span className="flex items-center gap-2">
          {hasErrors && (
            <span className="rounded-full border border-red-300 bg-red-50 px-2 py-0.5 text-xs font-semibold text-red-800">
              Review errors
            </span>
          )}
          <Icon
            name="expand_more"
            className="text-gray-500 transition-transform group-open:rotate-180"
          />
        </span>
      </summary>

      <div className="mt-5 space-y-6 border-t border-gray-100 pt-5">
        <p className="text-sm text-gray-600">
          These options are collapsed by default and are only sent with the
          assessment. Blank optional numeric fields use the server defaults.
        </p>

        <fieldset>
          <legend className="mb-3 text-sm font-semibold text-gray-900">
            Penetrance
          </legend>
          <div className="max-w-sm">
            <TextField
              label="Penetrance (0 to 1)"
              type="number"
              inputMode="decimal"
              min={0}
              max={1}
              step="any"
              value={values.penetrance}
              disabled={disabled}
              error={errors.penetrance}
              onChange={(value) => onChange({ penetrance: value })}
              helper="Optional. Values must be finite and between 0 and 1."
            />
          </div>
        </fieldset>

        <fieldset>
          <legend className="mb-3 text-sm font-semibold text-gray-900">
            Runs of homozygosity (ROH)
          </legend>
          <div className="space-y-4">
            <CheckboxField
              label="Compute runs of homozygosity per parent"
              checked={values.computeRoh}
              disabled={disabled}
              onChange={(checked) => onChange({ computeRoh: checked })}
              helper="When off, ROH summaries are not computed. Default is on."
            />
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <TextField
                label={`ROH minimum length (Mb, ${MIN_ROH_MIN_LENGTH_MB} to ${MAX_ROH_MIN_LENGTH_MB})`}
                type="number"
                inputMode="decimal"
                min={MIN_ROH_MIN_LENGTH_MB}
                max={MAX_ROH_MIN_LENGTH_MB}
                step="any"
                value={values.rohMinLengthMb}
                disabled={disabled}
                error={errors.rohMinLengthMb}
                onChange={(value) => onChange({ rohMinLengthMb: value })}
                helper="Default: 1.0 Mb."
              />
              <TextField
                label={`ROH minimum sites (${MIN_ROH_MIN_SITES} to ${MAX_ROH_MIN_SITES})`}
                type="number"
                inputMode="numeric"
                min={MIN_ROH_MIN_SITES}
                max={MAX_ROH_MIN_SITES}
                step={1}
                value={values.rohMinSites}
                disabled={disabled}
                error={errors.rohMinSites}
                onChange={(value) => onChange({ rohMinSites: value })}
                helper="Default: 25 sites."
              />
            </div>
          </div>
        </fieldset>

        <fieldset>
          <legend className="mb-3 text-sm font-semibold text-gray-900">
            Variant filtering
          </legend>
          <div className="space-y-4">
            <CheckboxField
              label="Require PASS filter status"
              checked={values.requirePass}
              disabled={disabled}
              onChange={(checked) => onChange({ requirePass: checked })}
              helper="When on, records that fail the VCF filter are skipped. Default is on."
            />
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <TextField
                label="Minimum read depth"
                type="number"
                inputMode="numeric"
                min={0}
                step={1}
                value={values.minDepth}
                disabled={disabled}
                error={errors.minDepth}
                onChange={(value) => onChange({ minDepth: value })}
                helper="Optional non-negative integer."
              />
              <TextField
                label="Minimum genotype quality"
                type="number"
                inputMode="numeric"
                min={0}
                step={1}
                value={values.minGenotypeQuality}
                disabled={disabled}
                error={errors.minGenotypeQuality}
                onChange={(value) =>
                  onChange({ minGenotypeQuality: value })
                }
                helper="Optional non-negative integer."
              />
            </div>
          </div>
        </fieldset>

        <fieldset>
          <legend className="mb-3 text-sm font-semibold text-gray-900">
            Sample selection
          </legend>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <TextField
              label="Parent 1 sample name"
              value={values.parent1Sample}
              disabled={disabled}
              onChange={(value) => onChange({ parent1Sample: value })}
              helper="Optional. Leave blank when the VCF contains a single sample."
            />
            <TextField
              label="Parent 2 sample name"
              value={values.parent2Sample}
              disabled={disabled}
              onChange={(value) => onChange({ parent2Sample: value })}
              helper="Optional. Leave blank when the VCF contains a single sample."
            />
          </div>
        </fieldset>
      </div>
    </details>
  );
}
