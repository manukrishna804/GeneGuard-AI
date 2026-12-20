import { useId, useRef } from 'react';
import { Icon } from './ui';

function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return 'unknown size';
  }
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function VcfUploadField({
  label,
  numberLabel,
  file,
  error,
  maxVcfMb,
  disabled = false,
  onFileChange,
}: {
  label: string;
  numberLabel: string;
  file: File | null;
  error?: string;
  maxVcfMb: number;
  disabled?: boolean;
  onFileChange: (file: File | null) => void;
}) {
  const inputId = useId();
  const errorId = useId();
  const helpId = useId();
  const inputRef = useRef<HTMLInputElement | null>(null);

  return (
    <div className="rounded-lg border border-gray-200 p-5">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-medium text-gray-900">
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-gray-100 text-xs font-bold text-gray-600">
            {numberLabel}
          </span>
          {label}
        </h3>
        {file && !disabled && (
          <button
            type="button"
            onClick={() => {
              if (inputRef.current) {
                inputRef.current.value = '';
              }
              onFileChange(null);
            }}
            className="rounded px-2 py-1 text-xs font-medium text-gray-600 hover:bg-gray-100 hover:text-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            Remove
          </button>
        )}
      </div>

      <label
        htmlFor={inputId}
        className={`flex min-h-32 cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed bg-gray-50 px-4 py-5 text-center transition-colors hover:bg-gray-100 focus-within:ring-2 focus-within:ring-primary ${
          error ? 'border-red-400' : 'border-gray-300'
        } ${disabled ? 'cursor-not-allowed opacity-60' : ''}`}
      >
        <Icon name="upload_file" className="mb-2 text-3xl text-gray-500" />
        {file ? (
          <span className="max-w-full break-all text-sm">
            <span className="block font-semibold text-primary">
              {file.name}
            </span>
            <span className="mt-1 block text-xs text-gray-600">
              {formatFileSize(file.size)}
            </span>
            <span className="mt-2 block text-xs font-medium text-primary">
              Click to choose a different file
            </span>
          </span>
        ) : (
          <span className="text-sm text-gray-600">
            <span className="font-semibold text-primary">
              Choose {label}
            </span>
            <span className="mt-1 block text-xs">
              .vcf or .vcf.gz · up to {maxVcfMb} MB
            </span>
          </span>
        )}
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
            onFileChange(selected);
          }}
        />
      </label>
      <p id={helpId} className="mt-2 text-xs text-gray-600">
        Only .vcf or .vcf.gz files are accepted. Maximum size: {maxVcfMb} MB.
      </p>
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
