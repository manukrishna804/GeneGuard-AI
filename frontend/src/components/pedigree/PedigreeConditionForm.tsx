import type { FormEvent } from 'react';

interface PedigreeConditionFormProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  saving: boolean;
  hasPedigree: boolean;
}

export default function PedigreeConditionForm({
  value,
  onChange,
  onSubmit,
  saving,
  hasPedigree,
}: PedigreeConditionFormProps) {
  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit();
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm"
    >
      <div className="mb-4">
        <h2 className="text-lg font-semibold text-gray-900">Condition</h2>
        <p className="mt-1 text-sm text-gray-500">
          {hasPedigree
            ? 'Update the condition tracked by this pedigree.'
            : 'Set a condition name to create this patient\'s pedigree.'}
        </p>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label
            htmlFor="pedigree-condition-name"
            className="mb-1 block text-xs font-semibold uppercase tracking-wider text-gray-500"
          >
            Condition name
          </label>
          <input
            id="pedigree-condition-name"
            type="text"
            value={value}
            onChange={(event) => onChange(event.target.value)}
            maxLength={200}
            disabled={saving}
            placeholder="Enter condition name"
            className="w-full rounded-lg border border-gray-200 bg-gray-50 px-4 py-2 text-sm text-gray-900 outline-none focus:border-primary focus:ring-1 focus:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
          />
        </div>
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-[#005049] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <span className="material-symbols-outlined text-lg" aria-hidden="true">
            save
          </span>
          {saving ? 'Saving…' : hasPedigree ? 'Update condition' : 'Save condition'}
        </button>
      </div>
    </form>
  );
}
