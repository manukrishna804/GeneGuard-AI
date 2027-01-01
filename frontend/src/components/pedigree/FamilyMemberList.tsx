import type { AffectedStatus, FamilyMember, Sex } from '../../types/familyPedigree';

const SEX_LABELS: Record<Sex, string> = {
  female: 'Female',
  male: 'Male',
  unknown: 'Unknown',
};

const AFFECTED_LABELS: Record<AffectedStatus, string> = {
  affected: 'Affected',
  unaffected: 'Unaffected',
  unknown: 'Unknown',
};

interface FamilyMemberListProps {
  members: FamilyMember[];
  busy: boolean;
  onEdit: (member: FamilyMember) => void;
  onDelete: (member: FamilyMember) => void;
}

export default function FamilyMemberList({
  members,
  busy,
  onEdit,
  onDelete,
}: FamilyMemberListProps) {
  if (members.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-gray-200 bg-gray-50 px-6 py-10 text-center">
        <span className="material-symbols-outlined mb-2 text-4xl text-gray-400" aria-hidden="true">
          group
        </span>
        <p className="text-sm font-medium text-gray-700">No family members yet</p>
        <p className="mt-1 text-xs text-gray-500">
          Add the proband and relatives to build this pedigree.
        </p>
      </div>
    );
  }

  const membersById = new Map(members.map((member) => [member.id, member]));
  const nameFor = (memberId: number | null) => {
    if (memberId === null) {
      return '—';
    }
    return membersById.get(memberId)?.name ?? `Unknown member (#${memberId})`;
  };

  return (
    <div className="overflow-x-auto rounded-lg border border-gray-200">
      <table className="w-full min-w-[720px] text-left text-sm">
        <thead className="bg-gray-50 text-[11px] font-bold uppercase tracking-wider text-gray-500">
          <tr>
            <th className="px-4 py-3">Name</th>
            <th className="px-4 py-3">Sex</th>
            <th className="px-4 py-3">Affected status</th>
            <th className="px-4 py-3">Proband</th>
            <th className="px-4 py-3">Mother</th>
            <th className="px-4 py-3">Father</th>
            <th className="px-4 py-3 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {members.map((member) => (
            <tr key={member.id} className="bg-white">
              <td className="px-4 py-3 font-medium text-gray-900">
                {member.name}
                <span className="ml-2 text-xs font-normal text-gray-400">#{member.id}</span>
              </td>
              <td className="px-4 py-3 text-gray-600">{SEX_LABELS[member.sex]}</td>
              <td className="px-4 py-3 text-gray-600">
                {AFFECTED_LABELS[member.affected_status]}
              </td>
              <td className="px-4 py-3">
                {member.is_proband ? (
                  <span className="inline-flex rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-xs font-semibold text-primary">
                    Yes
                  </span>
                ) : (
                  <span className="text-gray-400">No</span>
                )}
              </td>
              <td className="px-4 py-3 text-gray-600">{nameFor(member.mother_id)}</td>
              <td className="px-4 py-3 text-gray-600">{nameFor(member.father_id)}</td>
              <td className="px-4 py-3">
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => onEdit(member)}
                    disabled={busy}
                    className="inline-flex items-center gap-1 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-primary transition-colors hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <span className="material-symbols-outlined text-sm" aria-hidden="true">
                      edit
                    </span>
                    Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => onDelete(member)}
                    disabled={busy}
                    className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-medium text-red-700 transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <span className="material-symbols-outlined text-sm" aria-hidden="true">
                      delete
                    </span>
                    Delete
                  </button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
