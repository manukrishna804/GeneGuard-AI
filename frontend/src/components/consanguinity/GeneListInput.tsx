import { useId } from 'react';
import { MAX_GENE_SYMBOL_LENGTH, MAX_NEGATIVE_GENES, previewGeneInput } from './validation';
import { Icon } from './ui';

const GENE_PATTERN = /^[A-Z0-9._-]+$/;

export default function GeneListInput({
  label,
  value,
  error,
  disabled = false,
  onChange,
}: {
  label: string;
  value: string;
  error?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  const inputId = useId();
  const helpId = useId();
  const errorId = useId();
  const genes = previewGeneInput(value);

  return (
    <div>
      <label
        htmlFor={inputId}
        className="mb-1 block text-xs font-bold uppercase tracking-wider text-gray-700"
      >
        {label}
      </label>
      <textarea
        id={inputId}
        rows={2}
        value={value}
        disabled={disabled}
        placeholder="e.g. CFTR, HBB, SMN1"
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={`${helpId}${error ? ` ${errorId}` : ''}`}
        className={`w-full rounded-lg border bg-white px-3 py-2 text-sm text-gray-900 outline-none focus:ring-2 focus:ring-primary ${
          error ? 'border-red-400' : 'border-gray-300 focus:border-primary'
        }`}
      />
      <p id={helpId} className="mt-1 text-xs text-gray-600">
        Only genes with an explicit negative test result for this parent.
        Absence of a variant in a VCF is NOT treated as a negative result.
      </p>
      <p className="mt-1 text-xs text-gray-600">
        Separate symbols with commas, semicolons, or spaces. Up to{' '}
        {MAX_NEGATIVE_GENES} genes; each symbol up to{' '}
        {MAX_GENE_SYMBOL_LENGTH} characters. Input: {genes.length} gene
        {genes.length === 1 ? '' : 's'}.
      </p>
      {genes.length > 0 && (
        <ul
          className="mt-2 flex max-h-28 flex-wrap gap-1.5 overflow-y-auto"
          aria-label={`${label} preview`}
        >
          {genes.map((gene) => {
            const invalid =
              gene.length > MAX_GENE_SYMBOL_LENGTH || !GENE_PATTERN.test(gene);
            return (
              <li
                key={gene}
                className={`rounded-md border px-2 py-0.5 font-mono text-xs font-semibold ${
                  invalid
                    ? 'border-red-300 bg-red-50 text-red-800'
                    : 'border-primary/20 bg-primary/5 text-primary'
                }`}
              >
                {gene}
                {invalid && (
                  <span className="ml-1 font-sans font-normal">(invalid)</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {error && (
        <p
          id={errorId}
          role="alert"
          className="mt-2 flex items-start gap-1 text-sm font-medium text-red-700"
        >
          <Icon name="error" className="text-base" />
          <span>{error}</span>
        </p>
      )}
    </div>
  );
}
