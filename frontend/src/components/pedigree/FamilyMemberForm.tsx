import { useState } from 'react';
import type { FormEvent } from 'react';
import type {
  AffectedStatus,
  FamilyMember,
  FamilyMemberInput,
  Sex,
} from '../../types/familyPedigree';

interface FamilyMemberFormProps {
  mode: 'add' | 'edit';
  member: FamilyMember | null;
  members: FamilyMember[];
  saving: boolean;
  onSubmit: (payload: FamilyMemberInput) => void;
  onCancel: () => void;
}

export default function FamilyMemberForm({
  mode,
  member,
  members,
  saving,
  onSubmit,
  onCancel,
}: FamilyMemberFormProps) {
  const [name, setName] = useState(member?.name ?? '');
  const [sex, setSex] = useState<Sex>(member?.sex ?? 'unknown');
  const [affectedStatus, setAffectedStatus] = useState<AffectedStatus>(
    member?.affected_status ?? 'unknown',
  );
  const [isProband, setIsProband] = useState(member?.is_proband ?? false);
  const [motherId, setMotherId] = useState(
    member?.mother_id !== null && member?.mother_id !== undefined
      ? String(member.mother_id)
      : '',
  );
  const [fatherId, setFatherId] = useState(
    member?.father_id !== null && member?.father_id !== undefined
      ? String(member.father_id)
      : '',
  );

  const selfId = member?.id;
  const motherOptions = members.filter(
    (candidate) => candidate.sex === 'female' && candidate.id !== selfId,
  );
  const fatherOptions = members.filter(
    (candidate) => candidate.sex === 'male' && candidate.id !== selfId,
  );

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit({
      name,
      sex,
      affected_status: affectedStatus,
      is_proband: isProband,
      mother_id: motherId === '' ? null : Number(motherId),
      father_id: fatherId === '' ? null : Number(fatherId),
    });
  };

  const inputClass =
    'w-full rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-900 outline-none focus:border-primary focus:ring-1 focus:ring-primary disabled:cursor-not-allowed disabled:opacity-60';

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-xl border border-gray-200 bg-gray-50 p-4"
      aria-busy={saving}
    >
      <h3 className="text-sm font-semibold text-gray-900">
        {mode === 'edit' ? 'Edit family member' : 'Add family member'}
      </h3>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label
            htmlFor="family-member-name"
            className="mb-1 block text-xs font-semibold text-gray-600"
          >
            Name
          </label>
          <input
            id="family-member-name"
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={100}
            disabled={saving}
            placeholder="Enter member name"
            className={inputClass}
          />
        </div>

        <div>
          <label
            htmlFor="family-member-sex"
            className="mb-1 block text-xs font-semibold text-gray-600"
          >
            Sex
          </label>
          <select
            id="family-member-sex"
            value={sex}
            onChange={(event) => setSex(event.target.value as Sex)}
            disabled={saving}
            className={inputClass}
          >
            <option value="unknown">Unknown</option>
            <option value="female">Female</option>
            <option value="male">Male</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="family-member-affected-status"
            className="mb-1 block text-xs font-semibold text-gray-600"
          >
            Affected status
          </label>
          <select
            id="family-member-affected-status"
            value={affectedStatus}
            onChange={(event) => setAffectedStatus(event.target.value as AffectedStatus)}
            disabled={saving}
            className={inputClass}
          >
            <option value="unknown">Unknown</option>
            <option value="affected">Affected</option>
            <option value="unaffected">Unaffected</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="family-member-mother"
            className="mb-1 block text-xs font-semibold text-gray-600"
          >
            Mother
          </label>
          <select
            id="family-member-mother"
            value={motherId}
            onChange={(event) => setMotherId(event.target.value)}
            disabled={saving}
            className={inputClass}
          >
            <option value="">None</option>
            {motherOptions.map((candidate) => (
              <option key={candidate.id} value={String(candidate.id)}>
                {candidate.name} (ID: {candidate.id})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor="family-member-father"
            className="mb-1 block text-xs font-semibold text-gray-600"
          >
            Father
          </label>
          <select
            id="family-member-father"
            value={fatherId}
            onChange={(event) => setFatherId(event.target.value)}
            disabled={saving}
            className={inputClass}
          >
            <option value="">None</option>
            {fatherOptions.map((candidate) => (
              <option key={candidate.id} value={String(candidate.id)}>
                {candidate.name} (ID: {candidate.id})
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2 sm:col-span-2">
          <input
            id="family-member-proband"
            type="checkbox"
            checked={isProband}
            onChange={(event) => setIsProband(event.target.checked)}
            disabled={saving}
            className="h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
          />
          <label htmlFor="family-member-proband" className="text-sm text-gray-700">
            Proband (index case)
          </label>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <button
          type="submit"
          disabled={saving}
          className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-[#005049] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {saving ? 'Saving…' : mode === 'edit' ? 'Save changes' : 'Add member'}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={saving}
          className="rounded-lg border border-gray-200 bg-white px-4 py-2 text-sm font-medium text-gray-700 transition-colors hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
