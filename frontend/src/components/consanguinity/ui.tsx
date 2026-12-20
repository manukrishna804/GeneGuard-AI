import { useId, useState } from 'react';
import type { ReactNode } from 'react';

export function Icon({ name, className = '' }: { name: string; className?: string }) {
  return (
    <span className={`material-symbols-outlined shrink-0 ${className}`} aria-hidden="true">
      {name}
    </span>
  );
}

export function Collapsible({
  title,
  children,
  defaultOpen = false,
  summary,
  expanded,
  onToggle,
}: {
  title: string;
  children: ReactNode;
  defaultOpen?: boolean;
  summary?: string;
  expanded?: boolean;
  onToggle?: () => void;
}) {
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const open = expanded ?? internalOpen;
  const panelId = useId();
  const toggle = onToggle ?? (() => setInternalOpen((value) => !value));
  return (
    <section className="rounded-lg border border-gray-200 bg-white">
      <h3 className="text-base font-semibold text-gray-900">
        <button
          type="button"
          onClick={toggle}
          aria-expanded={open}
          aria-controls={panelId}
          className="flex w-full items-center justify-between gap-3 rounded-lg px-4 py-3 text-left hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <span className="flex items-center gap-2">
            <Icon name={open ? 'expand_more' : 'chevron_right'} className="text-lg text-gray-500" />
            <span>
              {title}
              {summary && <span className="ml-2 text-xs font-normal text-gray-500">{summary}</span>}
            </span>
          </span>
        </button>
      </h3>
      {open && (
        <div id={panelId} className="border-t border-gray-100 px-4 py-4 text-sm text-gray-700">
          {children}
        </div>
      )}
    </section>
  );
}

export function BulletList({
  items,
  emptyText = 'None reported.',
  className = '',
}: {
  items: Array<string | null | undefined> | null | undefined;
  emptyText?: string;
  className?: string;
}) {
  const visible = (items ?? []).filter(
    (item): item is string => typeof item === 'string' && item.trim() !== '',
  );
  if (visible.length === 0) return <p className="text-sm text-gray-500">{emptyText}</p>;
  return (
    <ul className={`list-disc space-y-1 pl-5 text-sm ${className}`}>
      {visible.map((item, index) => (
        <li key={`${index}-${item}`} className="break-words">
          {item}
        </li>
      ))}
    </ul>
  );
}

export function FieldError({ id, message }: { id?: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="mt-1 flex items-start gap-1 text-xs font-medium text-red-700">
      <Icon name="error" className="text-sm" />
      <span>{message}</span>
    </p>
  );
}

const inputClass = (hasError?: boolean) =>
  `w-full rounded-lg border bg-white px-3 py-2 text-sm text-gray-900 outline-none focus:ring-2 focus:ring-primary disabled:bg-gray-100 disabled:text-gray-500 ${
    hasError ? 'border-red-400' : 'border-gray-300 focus:border-primary'
  }`;

interface FieldShellProps {
  label: string;
  hint?: string;
  error?: string;
  required?: boolean;
  children: (ids: {
    inputId: string;
    describedBy: string | undefined;
    hasError: boolean;
  }) => ReactNode;
}

function FieldShell({ label, hint, error, required, children }: FieldShellProps) {
  const inputId = useId();
  const hintId = useId();
  const errorId = useId();
  const describedBy =
    [hint ? hintId : '', error ? errorId : ''].filter(Boolean).join(' ') || undefined;
  return (
    <div>
      <label htmlFor={inputId} className="mb-1 block text-xs font-semibold text-gray-700">
        {label}
        {required && <span className="ml-1 text-red-700">*</span>}
      </label>
      {children({ inputId, describedBy, hasError: Boolean(error) })}
      {hint && (
        <p id={hintId} className="mt-1 text-xs text-gray-600">
          {hint}
        </p>
      )}
      <FieldError id={errorId} message={error} />
    </div>
  );
}

export function TextInput({
  label,
  value,
  onChange,
  error,
  hint,
  maxLength,
  disabled = false,
  required = false,
  type = 'text',
  inputMode,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  hint?: string;
  maxLength?: number;
  disabled?: boolean;
  required?: boolean;
  type?: 'text' | 'number';
  inputMode?: 'text' | 'decimal' | 'numeric';
}) {
  return (
    <FieldShell label={label} hint={hint} error={error} required={required}>
      {({ inputId, describedBy, hasError }) => (
        <input
          id={inputId}
          type={type}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          maxLength={maxLength}
          disabled={disabled}
          required={required}
          inputMode={inputMode}
          aria-invalid={hasError || undefined}
          aria-describedby={describedBy}
          className={inputClass(hasError)}
        />
      )}
    </FieldShell>
  );
}

export function TextAreaInput({
  label,
  value,
  onChange,
  error,
  hint,
  rows = 2,
  disabled = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  hint?: string;
  rows?: number;
  disabled?: boolean;
}) {
  return (
    <FieldShell label={label} hint={hint} error={error}>
      {({ inputId, describedBy, hasError }) => (
        <textarea
          id={inputId}
          rows={rows}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          aria-invalid={hasError || undefined}
          aria-describedby={describedBy}
          className={inputClass(hasError)}
        />
      )}
    </FieldShell>
  );
}

export function SelectInput<T extends string>({
  label,
  value,
  options,
  onChange,
  error,
  hint,
  disabled = false,
  required = false,
}: {
  label: string;
  value: T;
  options: ReadonlyArray<{ value: T; label: string }>;
  onChange: (value: T) => void;
  error?: string;
  hint?: string;
  disabled?: boolean;
  required?: boolean;
}) {
  return (
    <FieldShell label={label} hint={hint} error={error} required={required}>
      {({ inputId, describedBy, hasError }) => (
        <select
          id={inputId}
          value={value}
          onChange={(event) => onChange(event.target.value as T)}
          disabled={disabled}
          required={required}
          aria-invalid={hasError || undefined}
          aria-describedby={describedBy}
          className={inputClass(hasError)}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </FieldShell>
  );
}
