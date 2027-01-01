import type { FamilyMember, PatternName, PedigreeAnalysis } from '../../types/familyPedigree';
import PatternCard from './PatternCard';

const PATTERN_ORDER: PatternName[] = [
  'autosomal_dominant',
  'autosomal_recessive',
  'x_linked_recessive',
  'x_linked_dominant',
];

interface PedigreeAnalysisPanelProps {
  analysis: PedigreeAnalysis;
  members: FamilyMember[];
}

export default function PedigreeAnalysisPanel({
  analysis,
  members,
}: PedigreeAnalysisPanelProps) {
  const memberNameById = new Map(members.map((member) => [member.id, member.name]));

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">Inheritance analysis</h2>
          <p className="mt-1 text-sm text-gray-500">
            Condition: <span className="font-medium text-gray-700">{analysis.condition_name}</span>
            <span className="mx-2 text-gray-300">·</span>
            {analysis.member_count} family {analysis.member_count === 1 ? 'member' : 'members'}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {PATTERN_ORDER.map((patternName) => {
          const pattern = analysis.patterns[patternName];
          if (!pattern) {
            return null;
          }
          return (
            <PatternCard
              key={patternName}
              name={patternName}
              analysis={pattern}
              memberNameById={memberNameById}
            />
          );
        })}
      </div>

      <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <span className="material-symbols-outlined mt-0.5 text-lg text-amber-700" aria-hidden="true">
          info
        </span>
        <p>{analysis.limitation_note}</p>
      </div>
    </section>
  );
}
