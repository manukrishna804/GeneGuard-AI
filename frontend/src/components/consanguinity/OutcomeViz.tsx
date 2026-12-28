import type { ParentSex, RiskFinding } from '../../types/consanguinity';
import { formatProbability } from './format';
import { OUTCOME_META, buildMitochondrial, type OutcomeKey } from './punnett';
import {
  CompoundHetDiagram,
  PunnettDiagram,
  XLinkedDiagrams,
} from './OutcomeDiagrams';

const OUTCOME_FILL: Record<OutcomeKey, string> = {
  affected: '#e11d48',
  carrier: '#f59e0b',
  unaffected: '#00685f',
};
const OUTCOME_INK: Record<OutcomeKey, string> = {
  affected: '#ffffff',
  carrier: '#451a03',
  unaffected: '#ffffff',
};
const OUTCOME_CHIP: Record<OutcomeKey, string> = {
  affected: 'border-rose-300 bg-rose-50 text-rose-900',
  carrier: 'border-amber-300 bg-amber-50 text-amber-950',
  unaffected: 'border-primary/40 bg-primary/5 text-gray-900',
};
const OUTCOMES: OutcomeKey[] = ['affected', 'carrier', 'unaffected'];

export function OutcomeLegend({ className = '' }: { className?: string }) {
  return (
    <ul
      aria-label="Outcome legend"
      className={`flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-700 ${className}`}
    >
      {OUTCOMES.map((key) => (
        <li key={key} className="inline-flex items-center gap-1">
          <span
            aria-hidden="true"
            className={`inline-flex h-4 w-4 items-center justify-center rounded-sm border text-[10px] font-bold ${OUTCOME_CHIP[key]}`}
          >
            {OUTCOME_META[key].letter}
          </span>
          {OUTCOME_META[key].label} ({OUTCOME_META[key].letter})
        </li>
      ))}
    </ul>
  );
}

export function OutcomeBar({
  affected,
  carrier,
  unaffected,
  compact = false,
}: {
  affected?: number | null;
  carrier?: number | null;
  unaffected?: number | null;
  compact?: boolean;
}) {
  const raw: Record<OutcomeKey, number | null | undefined> = {
    affected,
    carrier,
    unaffected,
  };
  if (OUTCOMES.every((key) => typeof raw[key] !== 'number' || !Number.isFinite(raw[key]))) {
    return null;
  }
  const values = OUTCOMES.map((key) => {
    const value = raw[key];
    return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : 0;
  });
  const total = values.reduce((sum, value) => sum + value, 0);
  if (total <= 0) return null;
  const label = `Affected ${formatProbability(affected)}, carrier ${formatProbability(
    carrier,
  )}, unaffected ${formatProbability(unaffected)}`;
  const shares = values.map((value) => value / total);
  const segments = OUTCOMES.map((key, index) => {
    const before = shares.slice(0, index).reduce((sum, share) => sum + share, 0);
    return {
      key,
      startPct: before * 100,
      share: shares[index],
      text: formatProbability(raw[key]),
    };
  });
  return (
    <div className="min-w-0">
      <div className="overflow-hidden rounded-sm border border-gray-400">
        <svg width="100%" height="24" role="img" aria-label={label} className="block">
          {segments.map((segment) =>
            segment.share > 0 ? (
              <rect
                key={segment.key}
                x={`${segment.startPct}%`}
                y={0}
                width={`${segment.share * 100}%`}
                height={24}
                fill={OUTCOME_FILL[segment.key]}
              />
            ) : null,
          )}
          {segments.map((segment) =>
            segment.share >= 0.15 ? (
              <text
                key={segment.key}
                x={`${segment.startPct + segment.share * 50}%`}
                y={16}
                textAnchor="middle"
                fontSize={10.5}
                fontWeight={700}
                fill={OUTCOME_INK[segment.key]}
              >
                {OUTCOME_META[segment.key].letter} {segment.text}
              </text>
            ) : null,
          )}
        </svg>
      </div>
      {compact ? (
        <p className="mt-1 whitespace-nowrap text-xs text-gray-800">
          <span className="font-semibold">A</span> {formatProbability(affected)} /{' '}
          <span className="font-semibold">C</span> {formatProbability(carrier)} /{' '}
          <span className="font-semibold">U</span> {formatProbability(unaffected)}
        </p>
      ) : (
        <p className="mt-1.5 text-xs text-gray-800">
          Affected (A) <span className="font-semibold">{formatProbability(affected)}</span> ·
          Carrier (C) <span className="font-semibold">{formatProbability(carrier)}</span> ·
          Unaffected (U) <span className="font-semibold">{formatProbability(unaffected)}</span>
        </p>
      )}
    </div>
  );
}

export function TransmissionBar({
  value,
  label = 'Transmission probability',
  tone = 'neutral',
}: {
  value: number;
  label?: string;
  tone?: 'neutral' | 'affected';
}) {
  if (!Number.isFinite(value)) return null;
  const clamped = Math.min(1, Math.max(0, value));
  const fill = tone === 'affected' ? OUTCOME_FILL.affected : '#00685f';
  const ink = tone === 'affected' ? OUTCOME_INK.affected : '#ffffff';
  const width = clamped * 100;
  return (
    <div className="min-w-0">
      <div className="overflow-hidden rounded-sm border border-gray-400">
        <svg
          width="100%"
          height="18"
          role="img"
          aria-label={`${label} ${formatProbability(value)}`}
          className="block"
        >
          <rect x={0} y={0} width="100%" height={18} fill="#f3f4f6" />
          {width > 0 && <rect x={0} y={0} width={`${width}%`} height={18} fill={fill} />}
          {clamped >= 0.2 && (
            <text
              x={`${width / 2}%`}
              y={12.5}
              textAnchor="middle"
              fontSize={10}
              fontWeight={700}
              fill={ink}
            >
              {formatProbability(value)}
            </text>
          )}
        </svg>
      </div>
      <p className="mt-1 text-xs text-gray-800">
        {label}: <span className="font-semibold">{formatProbability(value)}</span>
      </p>
    </div>
  );
}

export function AffectedEstimateBar({ value }: { value: number }) {
  return <TransmissionBar value={value} label="Affected (A)" tone="affected" />;
}

function MitochondrialDiagram({ finding }: { finding: RiskFinding }) {
  const mito = buildMitochondrial({
    inheritance: finding.inheritance,
    transmissionProbability: finding.calculation?.transmission_probability,
  });
  if (!mito) return null;
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-gray-800">Passed on through the mother</p>
      <TransmissionBar value={mito.transmission} />
    </div>
  );
}

export default function OutcomeDiagram({
  finding,
  parent1Sex = 'unknown',
  parent2Sex = 'unknown',
  parent1GenomeBuild = null,
  parent2GenomeBuild = null,
}: {
  finding: RiskFinding;
  parent1Sex?: ParentSex;
  parent2Sex?: ParentSex;
  parent1GenomeBuild?: string | null;
  parent2GenomeBuild?: string | null;
}) {
  if (!finding.calculation) return null;
  let diagram = null;
  if (finding.finding_type === 'same_gene_different_variant') {
    diagram = (
      <CompoundHetDiagram
        finding={finding}
        parent1GenomeBuild={parent1GenomeBuild}
        parent2GenomeBuild={parent2GenomeBuild}
      />
    );
  } else if (
    finding.inheritance === 'autosomal_recessive' ||
    finding.inheritance === 'autosomal_dominant'
  ) {
    diagram = (
      <PunnettDiagram finding={finding} parent1Sex={parent1Sex} parent2Sex={parent2Sex} />
    );
  } else if (
    finding.inheritance === 'x_linked_recessive' ||
    finding.inheritance === 'x_linked_dominant'
  ) {
    diagram = (
      <XLinkedDiagrams finding={finding} parent1Sex={parent1Sex} parent2Sex={parent2Sex} />
    );
  } else if (finding.inheritance === 'mitochondrial') {
    diagram = <MitochondrialDiagram finding={finding} />;
  }
  if (!diagram) return null;
  return (
    <div className="space-y-2">
      {diagram}
      {finding.inheritance !== 'mitochondrial' && <OutcomeLegend />}
    </div>
  );
}
