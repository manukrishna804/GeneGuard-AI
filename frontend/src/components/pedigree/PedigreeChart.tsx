import { useId, useMemo } from 'react';
import type { ReactNode } from 'react';
import type { FamilyMember } from '../../types/familyPedigree';
import {
  PEDIGREE_SYMBOL_HALF,
  layoutPedigree,
} from './pedigreeLayout';

const AFFECTED_FILL = '#0f766e';
const AFFECTED_STROKE = '#134e4a';
const EMPTY_FILL = '#ffffff';
const SYMBOL_STROKE = '#334155';
const LINE_STROKE = '#64748b';
const COUPLE_STROKE = '#475569';

function shortenName(name: string, maximumLength = 14): string {
  const trimmed = name.trim();
  if (trimmed.length === 0) return 'Unnamed';
  if (trimmed.length <= maximumLength) return trimmed;
  return `${trimmed.slice(0, maximumLength - 1)}…`;
}

function PedigreeSymbol({
  x,
  y,
  member,
}: {
  x: number;
  y: number;
  member: FamilyMember;
}) {
  const isAffected = member.affected_status === 'affected';
  const isUnknownStatus = member.affected_status === 'unknown';
  const fill = isAffected ? AFFECTED_FILL : EMPTY_FILL;
  const stroke = isAffected ? AFFECTED_STROKE : SYMBOL_STROKE;
  const half = PEDIGREE_SYMBOL_HALF;

  return (
    <g>
      {member.sex === 'male' && (
        <rect
          x={x - half}
          y={y - half}
          width={half * 2}
          height={half * 2}
          fill={fill}
          stroke={stroke}
          strokeWidth={2.2}
        />
      )}
      {member.sex === 'female' && (
        <circle
          cx={x}
          cy={y}
          r={half}
          fill={fill}
          stroke={stroke}
          strokeWidth={2.2}
        />
      )}
      {member.sex === 'unknown' && (
        <polygon
          points={`${x},${y - half} ${x + half},${y} ${x},${y + half} ${x - half},${y}`}
          fill={fill}
          stroke={stroke}
          strokeWidth={2.2}
        />
      )}
      {isUnknownStatus && (
        <text
          x={x}
          y={y}
          textAnchor="middle"
          dominantBaseline="central"
          fontSize="20"
          fontWeight="700"
          fill={SYMBOL_STROKE}
        >
          ?
        </text>
      )}
    </g>
  );
}

function LegendShape({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-gray-600">
      <svg
        width="22"
        height="22"
        viewBox="0 0 24 24"
        aria-hidden="true"
        className="shrink-0"
      >
        {children}
      </svg>
      {label}
    </span>
  );
}

function PedigreeLegend() {
  return (
    <div
      className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-gray-100 bg-gray-50 px-3 py-2"
      aria-label="Pedigree chart legend"
    >
      <LegendShape label="Male">
        <rect
          x="4"
          y="4"
          width="16"
          height="16"
          fill={EMPTY_FILL}
          stroke={SYMBOL_STROKE}
          strokeWidth="1.7"
        />
      </LegendShape>
      <LegendShape label="Female">
        <circle
          cx="12"
          cy="12"
          r="8"
          fill={EMPTY_FILL}
          stroke={SYMBOL_STROKE}
          strokeWidth="1.7"
        />
      </LegendShape>
      <LegendShape label="Unknown sex">
        <polygon
          points="12,3 21,12 12,21 3,12"
          fill={EMPTY_FILL}
          stroke={SYMBOL_STROKE}
          strokeWidth="1.7"
        />
      </LegendShape>
      <LegendShape label="Affected">
        <rect
          x="4"
          y="4"
          width="16"
          height="16"
          fill={AFFECTED_FILL}
          stroke={AFFECTED_STROKE}
          strokeWidth="1.7"
        />
      </LegendShape>
      <LegendShape label="Unaffected">
        <rect
          x="4"
          y="4"
          width="16"
          height="16"
          fill={EMPTY_FILL}
          stroke={SYMBOL_STROKE}
          strokeWidth="1.7"
        />
      </LegendShape>
      <LegendShape label="Unknown status">
        <rect
          x="4"
          y="4"
          width="16"
          height="16"
          fill={EMPTY_FILL}
          stroke={SYMBOL_STROKE}
          strokeWidth="1.7"
        />
        <text
          x="12"
          y="12"
          textAnchor="middle"
          dominantBaseline="central"
          fontSize="11"
          fontWeight="700"
          fill={SYMBOL_STROKE}
        >
          ?
        </text>
      </LegendShape>
      <LegendShape label="Proband">
        <line
          x1="20"
          y1="4"
          x2="14"
          y2="10"
          stroke="#111827"
          strokeWidth="1.6"
        />
        <polygon points="10,14 15,12 12,9" fill="#111827" />
      </LegendShape>
    </div>
  );
}

interface PedigreeChartProps {
  members: FamilyMember[];
}

export default function PedigreeChart({ members }: PedigreeChartProps) {
  const arrowMarkerId = `pedigree-arrow-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;
  const layout = useMemo(() => layoutPedigree(members), [members]);
  const memberById = useMemo(
    () => new Map(members.map((member) => [member.id, member])),
    [members],
  );

  return (
    <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">Pedigree chart</h2>
          <p className="mt-1 text-sm text-gray-500">
            {members.length} {members.length === 1 ? 'member' : 'members'} shown
            {layout.supported && layout.generationCount > 0
              ? ` across ${layout.generationCount} ${
                  layout.generationCount === 1 ? 'generation' : 'generations'
                }`
              : ''}
          </p>
        </div>
      </div>

      {!layout.supported ? (
        <div
          role="status"
          className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"
        >
          <span
            className="material-symbols-outlined mt-0.5 text-xl text-amber-700"
            aria-hidden="true"
          >
            warning
          </span>
          <div>
            <h3 className="font-semibold">Chart not supported for this family</h3>
            <p className="mt-1">{layout.reason}</p>
            <p className="mt-2 text-xs text-amber-800">
              The family member list and inheritance analysis remain available below.
            </p>
          </div>
        </div>
      ) : layout.nodes.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-gray-200 bg-gray-50 px-6 py-10 text-center">
          <span
            className="material-symbols-outlined mb-2 text-4xl text-gray-400"
            aria-hidden="true"
          >
            account_tree
          </span>
          <p className="text-sm font-medium text-gray-700">No members to chart yet</p>
          <p className="mt-1 text-xs text-gray-500">
            Add family members to see the pedigree chart.
          </p>
        </div>
      ) : (
        <>
          <PedigreeLegend />
          <div className="overflow-x-auto rounded-lg border border-gray-100 bg-gray-50/60 p-2">
            <svg
              width={layout.width}
              height={layout.height}
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              role="img"
              aria-label="Pedigree chart"
              className="block max-w-none"
            >
              <defs>
                <marker
                  id={arrowMarkerId}
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="4"
                  orient="auto"
                  markerUnits="userSpaceOnUse"
                >
                  <path d="M0,0 L8,4 L0,8 Z" fill="#111827" />
                </marker>
              </defs>

              <g aria-hidden="true">
                {layout.lines.map((line, index) => (
                  <line
                    key={`${line.unionKey}-${line.kind}-${index}`}
                    x1={line.x1}
                    y1={line.y1}
                    x2={line.x2}
                    y2={line.y2}
                    stroke={line.kind === 'couple' ? COUPLE_STROKE : LINE_STROKE}
                    strokeWidth={line.kind === 'couple' ? 2.25 : 1.75}
                    strokeLinecap="round"
                  />
                ))}
              </g>

              <g>
                {layout.nodes.map((node) => {
                  const member = memberById.get(node.memberId);
                  if (!member) return null;
                  const label = shortenName(member.name);
                  const labelWidth = Math.max(28, label.length * 8 + 10);
                  return (
                    <g key={node.memberId}>
                      <title>{member.name}</title>
                      {member.is_proband && (
                        <line
                          x1={node.x + 46}
                          y1={node.y - 46}
                          x2={node.x + 28}
                          y2={node.y - 28}
                          stroke="#111827"
                          strokeWidth="2"
                          markerEnd={`url(#${arrowMarkerId})`}
                        />
                      )}
                      <PedigreeSymbol
                        x={node.x}
                        y={node.y}
                        member={member}
                      />
                      <rect
                        x={node.x - labelWidth / 2}
                        y={node.y + PEDIGREE_SYMBOL_HALF + 8}
                        width={labelWidth}
                        height={18}
                        fill="#ffffff"
                      />
                      <text
                        x={node.x}
                        y={node.y + PEDIGREE_SYMBOL_HALF + 20}
                        textAnchor="middle"
                        fontSize="12"
                        fontWeight="600"
                        fill="#374151"
                      >
                        {label}
                      </text>
                    </g>
                  );
                })}
              </g>
            </svg>
          </div>
        </>
      )}
    </section>
  );
}
