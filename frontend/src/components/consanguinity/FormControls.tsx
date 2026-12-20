import { useId } from 'react';
import type { ReactNode } from 'react';
import { Icon } from './ui';

export function FieldError({ id, message }: { id?: string; message?: string }) {
  if (!message) {
    return null;
  }
  return (
    <p
      id={id}
      role="alert"
      className="mt-1 flex items-start gap-1 text-xs font-medium text-red-700"
    >
      <Icon name="error" className="text-sm" />
      <span>{message}</span>
    </p>
  );
}

const inputBase =
  'w-full rounded-lg border bg-white px-3 py-2 text-sm text-gray-900 outline-none focus:ring-2 focus:ring-primary disabled:bg-gray-100 disabled:text-gray-500';

export function TextField({
  label,
  value,
  onChange,
  error,
  placeholder,
  maxLength,
  disabled = false,
  type = 'text',
  helper,
  inputMode,
  min,
  max,
  step,
  list,
  required = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  placeholder?: string;
  maxLength?: number;
  disabled?: boolean;
  type?: 'text' | 'number';
  helper?: string;
  inputMode?: 'text' | 'decimal' | 'numeric';
  min?: number;
  max?: number;
  step?: number | string;
  list?: string;
  required?: boolean;
}) {
  const id = useId();
  const helpId = useId();
  const errorId = useId();
  return (
    <div>
      <label
        htmlFor={id}
        className="mb-1 block text-xs font-bold uppercase tracking-wider text-gray-700"
      >
        {label}
        {required && <span className="ml-1 text-red-700">*</span>}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        maxLength={maxLength}
        disabled={disabled}
        inputMode={inputMode}
        min={min}
        max={max}
        step={step}
        list={list}
        required={required}
        aria-invalid={error ? true : undefined}
        aria-describedby={`${helper ? helpId : ''}${error ? ` ${errorId}` : ''}`.trim() || undefined}
        className={`${inputBase} ${
          error ? 'border-red-400' : 'border-gray-300 focus:border-primary'
        }`}
      />
      {helper && (
        <p id={helpId} className="mt-1 text-xs text-gray-600">
          {helper}
        </p>
      )}
      <FieldError id={errorId} message={error} />
    </div>
  );
}

export function TextAreaField({
  label,
  value,
  onChange,
  error,
  placeholder,
  maxLength,
  disabled = false,
  helper,
  rows = 2,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  placeholder?: string;
  maxLength?: number;
  disabled?: boolean;
  helper?: string;
  rows?: number;
}) {
  const id = useId();
  const helpId = useId();
  const errorId = useId();
  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-2">
        <label
          htmlFor={id}
          className="block text-xs font-bold uppercase tracking-wider text-gray-700"
        >
          {label}
        </label>
        {maxLength !== undefined && (
          <span className="text-[11px] text-gray-500">
            {value.length}/{maxLength}
          </span>
        )}
      </div>
      <textarea
        id={id}
        rows={rows}
        value={value}
        placeholder={placeholder}
        maxLength={maxLength}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={`${helper ? helpId : ''}${error ? ` ${errorId}` : ''}`.trim() || undefined}
        className={`${inputBase} ${
          error ? 'border-red-400' : 'border-gray-300 focus:border-primary'
        }`}
      />
      {helper && (
        <p id={helpId} className="mt-1 text-xs text-gray-600">
          {helper}
        </p>
      )}
      <FieldError id={errorId} message={error} />
    </div>
  );
}

export function SelectField<T extends string>({
  label,
  value,
  options,
  onChange,
  error,
  disabled = false,
  helper,
  required = false,
}: {
  label: string;
  value: T;
  options: ReadonlyArray<{ value: T; label: string }>;
  onChange: (value: T) => void;
  error?: string;
  disabled?: boolean;
  helper?: string;
  required?: boolean;
}) {
  const id = useId();
  const helpId = useId();
  const errorId = useId();
  return (
    <div>
      <label
        htmlFor={id}
        className="mb-1 block text-xs font-bold uppercase tracking-wider text-gray-700"
      >
        {label}
        {required && <span className="ml-1 text-red-700">*</span>}
      </label>
      <select
        id={id}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value as T)}
        aria-invalid={error ? true : undefined}
        aria-describedby={`${helper ? helpId : ''}${error ? ` ${errorId}` : ''}`.trim() || undefined}
        className={`${inputBase} ${
          error ? 'border-red-400' : 'border-gray-300 focus:border-primary'
        }`}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      {helper && (
        <p id={helpId} className="mt-1 text-xs text-gray-600">
          {helper}
        </p>
      )}
      <FieldError id={errorId} message={error} />
    </div>
  );
}

export function Fieldset({
  legend,
  children,
  variant = 'plain',
}: {
  legend: string;
  children: ReactNode;
  variant?: 'plain' | 'subtle';
}) {
  return (
    <fieldset
      className={
        variant === 'subtle'
          ? 'rounded-lg border border-gray-200 bg-gray-50 p-4'
          : ''
      }
    >
      <legend className="mb-2 text-sm font-semibold text-gray-900">
        {legend}
      </legend>
      {children}
    </fieldset>
  );
}
