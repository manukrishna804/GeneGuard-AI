import type {
  AnalysisObservation,
  PatternAnalysis,
  PatternName,
  PatternResult,
} from '../../types/familyPedigree';

const PATTERN_TITLES: Record<PatternName, string> = {
  autosomal_dominant: 'Autosomal dominant',
  autosomal_recessive: 'Autosomal recessive',
  x_linked_recessive: 'X-linked recessive',
  x_linked_dominant: 'X-linked dominant',
};

const RESULT_LABELS: Record<PatternResult, string> = {
  possible: 'Possible',
  unlikely: 'Unlikely',
  insufficient_information: 'No distinguishing evidence',
};

const RESULT_STYLES: Record<PatternResult, string> = {
  possible: 'border-blue-200 bg-blue-50 text-blue-800',
  unlikely: 'border-red-200 bg-red-50 text-red-700',
  insufficient_information: 'border-gray-200 bg-gray-100 text-gray-600',
};

interface PatternCardProps {
  name: PatternName;
  analysis: PatternAnalysis;
  memberNameById: ReadonlyMap<number, string>;
}

function ObservationList({
  title,
  observations,
  memberNameById,
}: {
  title: string;
  observations: AnalysisObservation[];
  memberNameById: ReadonlyMap<number, string>;
}) {
  return (
    <div>
      <h4 className="text-[11px] font-bold uppercase tracking-wider text-gray-500">
        {title} ({observations.length})
      </h4>
      {observations.length === 0 ? (
        <p className="mt-2 text-xs text-gray-400">None</p>
      ) : (
        <ul className="mt-2 space-y-2">
          {observations.map((observation, index) => {
            const names = observation.member_ids.map(
              (id) => memberNameById.get(id) ?? `Unknown member (#${id})`,
            );
            return (
              <li
                key={`${observation.rule}-${index}`}
                className="rounded-lg border border-gray-100 bg-gray-50 px-3 py-2"
              >
                <p className="text-xs font-medium text-gray-800">{observation.rule}</p>
                {names.length > 0 && (
                  <p className="mt-1 text-xs text-gray-500">{names.join(', ')}</p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export default function PatternCard({
  name,
  analysis,
  memberNameById,
}: PatternCardProps) {
  return (
    <article className="flex flex-col gap-4 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className="text-base font-semibold text-gray-900">{PATTERN_TITLES[name]}</h3>
        <span
          className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-semibold ${RESULT_STYLES[analysis.result]}`}
        >
          {RESULT_LABELS[analysis.result]}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <ObservationList
          title="Supporting observations"
          observations={analysis.supporting_observations}
          memberNameById={memberNameById}
        />
        <ObservationList
          title="Opposing observations"
          observations={analysis.opposing_observations}
          memberNameById={memberNameById}
        />
      </div>
    </article>
  );
}
