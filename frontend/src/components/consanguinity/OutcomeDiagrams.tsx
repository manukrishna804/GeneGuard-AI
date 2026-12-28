import type { ParentSex, RiskFinding } from '../../types/consanguinity';
import { formatProbability, variantDisplay } from './format';
import {
  buildCompoundHet,
  buildPunnett,
  buildXLinkedSquares,
  type DiagramCell,
  type OutcomeKey,
} from './punnett';

export interface DiagramProps {
  finding: RiskFinding;
  parent1Sex?: ParentSex;
  parent2Sex?: ParentSex;
  parent1GenomeBuild?: string | null;
  parent2GenomeBuild?: string | null;
}

const OUTCOME_FILL: Record<OutcomeKey, string> = {
  affected: '#e11d48',
  carrier: '#f59e0b',
  unaffected: '#00685f',
};
const OUTCOME_TINT: Record<OutcomeKey, string> = {
  affected: '#fff1f2',
  carrier: '#fffbeb',
  unaffected: '#e6f4f2',
};
const OUTCOME_STROKE: Record<OutcomeKey, string> = {
  affected: '#e11d48',
  carrier: '#d97706',
  unaffected: '#00685f',
};
const OUTCOME_TEXT: Record<OutcomeKey, string> = {
  affected: '#881337',
  carrier: '#78350f',
  unaffected: '#064e3b',
};
const OUTCOME_INK: Record<OutcomeKey, string> = {
  affected: '#ffffff',
  carrier: '#451a03',
  unaffected: '#ffffff',
};

function SvgCell({
  cell,
  x,
  y,
  w,
  h,
  lines,
}: {
  cell: DiagramCell;
  x: number;
  y: number;
  w: number;
  h: number;
  lines: string[];
}) {
  const compact = w < 110;
  const cx = x + w / 2;
  const badgeX = x + (compact ? 11 : 17);
  const badgeY = y + (compact ? 11 : 17);
  const badgeR = compact ? 7.5 : 10;
  const lineGap = compact ? 13 : 14;
  const startY = compact
    ? y + h / 2 + 1
    : y + h / 2 - ((lines.length - 1) * lineGap) / 2 + 4;
  return (
    <g>
      <rect
        x={x}
        y={y}
        width={w}
        height={h}
        rx={8}
        fill={OUTCOME_TINT[cell.outcome]}
        stroke={OUTCOME_STROKE[cell.outcome]}
        strokeWidth={1.5}
      />
      <circle cx={badgeX} cy={badgeY} r={badgeR} fill={OUTCOME_FILL[cell.outcome]} />
      <text
        x={badgeX}
        y={badgeY + (compact ? 3 : 4)}
        textAnchor="middle"
        fontSize={compact ? 9 : 11}
        fontWeight={700}
        fill={OUTCOME_INK[cell.outcome]}
      >
        {cell.letter}
      </text>
      {lines.map((line, index) => (
        <text
          key={index}
          x={cx}
          y={startY + index * lineGap}
          textAnchor="middle"
          fontSize={index === 0 ? (compact ? 12 : 13) : compact ? 10 : 11}
          fontWeight={index === 0 ? 700 : 500}
          fill={OUTCOME_TEXT[cell.outcome]}
        >
          {line}
        </text>
      ))}
    </g>
  );
}

function sexHeader(label: string, sex?: ParentSex): string {
  return sex === 'female' || sex === 'male' ? `${label} (${sex})` : label;
}

export function PunnettDiagram({ finding, parent1Sex, parent2Sex }: DiagramProps) {
  const calc = finding.calculation;
  const result = calc
    ? buildPunnett({
        inheritance: finding.inheritance,
        parent1Genotype: calc.parent1_genotype,
        parent2Genotype: calc.parent2_genotype,
        probabilities: calc,
      })
    : null;
  if (!calc || !result) return null;
  const counts = { affected: 0, carrier: 0, unaffected: 0 };
  for (const cell of result.cells) counts[cell.outcome] += 1;
  const aria =
    `Punnett square for ${finding.gene || 'this finding'}: ` +
    `${counts.affected} affected, ${counts.carrier} carrier, ${counts.unaffected} unaffected ` +
    `of 4 combinations. Affected ${formatProbability(calc.affected_probability)}, ` +
    `carrier ${formatProbability(calc.carrier_probability)}, unaffected ${formatProbability(
      calc.unaffected_probability,
    )}.`;
  return (
    <figure className="space-y-1">
      <svg viewBox="0 0 360 202" role="img" aria-label={aria} className="block h-auto w-full max-w-md">
        <text x={162} y={13} textAnchor="middle" fontSize={10.5} fontWeight={600} fill="#111827">
          {sexHeader('Parent 1', parent1Sex)}
        </text>
        <text x={48} y={13} textAnchor="middle" fontSize={10.5} fontWeight={600} fill="#111827">
          {sexHeader('Parent 2', parent2Sex)}
        </text>
        {result.parent1Gametes.map((gamete, index) => (
          <text key={`p1-${index}`} x={96 + index * 132 + 64} y={36} textAnchor="middle" fontSize={12} fontWeight={700} fill="#374151">
            {gamete}
          </text>
        ))}
        {result.parent2Gametes.map((gamete, index) => (
          <text key={`p2-${index}`} x={48} y={52 + index * 72 + 38} textAnchor="middle" fontSize={12} fontWeight={700} fill="#374151">
            {gamete}
          </text>
        ))}
        {result.cells.map((cell, index) => (
          <SvgCell
            key={index}
            cell={cell}
            x={96 + (index % 2) * 132}
            y={52 + Math.floor(index / 2) * 72}
            w={128}
            h={68}
            lines={[cell.genotype, cell.label]}
          />
        ))}
      </svg>
      <figcaption className="text-xs text-gray-600">N = normal allele, V = variant allele</figcaption>
    </figure>
  );
}

export function XLinkedDiagrams({ finding, parent1Sex, parent2Sex }: DiagramProps) {
  const calc = finding.calculation;
  if (!calc) return null;
  let motherGenotype: string | null | undefined;
  let fatherGenotype: string | null | undefined;
  if (parent1Sex === 'female' && parent2Sex === 'male') {
    motherGenotype = calc.parent1_genotype;
    fatherGenotype = calc.parent2_genotype;
  } else if (parent2Sex === 'female' && parent1Sex === 'male') {
    motherGenotype = calc.parent2_genotype;
    fatherGenotype = calc.parent1_genotype;
  } else {
    return null;
  }
  const result = buildXLinkedSquares({
    inheritance: finding.inheritance,
    motherGenotype,
    fatherGenotype,
    byOffspringSex: calc.by_offspring_sex,
  });
  if (!result) return null;
  const miniSquare = (title: string, cells: DiagramCell[]) => {
    const counts = { affected: 0, carrier: 0, unaffected: 0 };
    for (const cell of cells) counts[cell.outcome] += 1;
    const aria =
      `${title} for ${finding.gene || 'this finding'}: ` +
      `${counts.affected} affected, ${counts.carrier} carrier, ${counts.unaffected} unaffected ` +
      'of 2 equally likely combinations.';
    return (
      <div>
        <p className="mt-2 text-xs font-semibold text-gray-800">{title}</p>
        <svg viewBox="0 0 240 112" role="img" aria-label={aria} className="block h-auto w-full">
          <text x={142} y={13} textAnchor="middle" fontSize={9.5} fontWeight={600} fill="#374151">
            Mother&apos;s X alleles
          </text>
          <text x={24} y={13} textAnchor="middle" fontSize={9.5} fontWeight={600} fill="#374151">
            Father
          </text>
          {result.motherGametes.map((gamete, index) => (
            <text key={index} x={52 + index * 94 + 44} y={30} textAnchor="middle" fontSize={11} fontWeight={700} fill="#374151">
              {gamete}
            </text>
          ))}
          <text x={24} y={74} textAnchor="middle" fontSize={10.5} fontWeight={700} fill="#374151">
            {title === 'Daughters' ? `X (${result.fatherAllele})` : 'Y'}
          </text>
          {cells.map((cell, index) => (
            <SvgCell key={index} cell={cell} x={52 + index * 94} y={38} w={88} h={66} lines={[cell.genotype, cell.label]} />
          ))}
        </svg>
      </div>
    );
  };
  return (
    <figure className="space-y-1">
      <div className="grid gap-3 sm:grid-cols-2">
        {miniSquare('Daughters', result.daughters)}
        {miniSquare('Sons', result.sons)}
      </div>
      <figcaption className="text-xs text-gray-600">N = normal allele, V = variant allele</figcaption>
    </figure>
  );
}

export function CompoundHetDiagram({
  finding,
  parent1GenomeBuild,
  parent2GenomeBuild,
}: DiagramProps) {
  const calc = finding.calculation;
  const result = buildCompoundHet({
    findingType: finding.finding_type,
    inheritance: finding.inheritance,
    parent1Genotype: calc?.parent1_genotype,
    parent2Genotype: calc?.parent2_genotype,
    parent1Variants: finding.parent1_variants,
    parent2Variants: finding.parent2_variants,
    affectedProbability: calc?.affected_probability,
    carrierProbability: calc?.carrier_probability,
    unaffectedProbability: calc?.unaffected_probability,
  });
  if (!calc || !result) return null;
  const variantA = finding.parent1_variants?.[0];
  const variantB = finding.parent2_variants?.[0];
  const displayA = variantA
    ? variantDisplay(variantA, parent1GenomeBuild)
    : { primary: result.variantA, build: null };
  const displayB = variantB
    ? variantDisplay(variantB, parent2GenomeBuild)
    : { primary: result.variantB, build: null };
  const shortLabel = (label: string, fallback: string) => {
    const text = label.trim() || fallback;
    return text.length > 24 ? `${text.slice(0, 23)}…` : text;
  };
  const labelA = shortLabel(displayA.primary, result.variantA);
  const labelB = shortLabel(displayB.primary, result.variantB);
  const splitLabel = (cell: DiagramCell) => {
    const separator = cell.label.indexOf(':');
    if (separator < 0) return [cell.label];
    return [cell.label.slice(0, separator + 1), cell.label.slice(separator + 1).trim()];
  };
  const aria =
    `Compound heterozygous diagram for ${finding.gene || 'this finding'}: ` +
    `variant A ${displayA.primary}${displayA.build ? ` (${displayA.build})` : ''} in Parent 1 and ` +
    `variant B ${displayB.primary}${displayB.build ? ` (${displayB.build})` : ''} in Parent 2. ` +
    `1 affected, 2 carrier, 1 unaffected of 4 combinations. ` +
    `Affected ${formatProbability(calc.affected_probability)}, ` +
    `carrier ${formatProbability(calc.carrier_probability)}, unaffected ${formatProbability(
      calc.unaffected_probability,
    )}.`;
  return (
    <figure className="max-w-[520px] space-y-1">
      <p className="break-words text-xs text-gray-700">
        Variant A = <span className="font-mono">{displayA.primary}</span>
        {displayA.build && (
          <span className="ml-1 text-[11px] text-gray-500">({displayA.build})</span>
        )}{' '}
        · Variant B = <span className="font-mono">{displayB.primary}</span>
        {displayB.build && (
          <span className="ml-1 text-[11px] text-gray-500">({displayB.build})</span>
        )}
      </p>
      <svg
        viewBox="0 0 436 194"
        role="img"
        aria-label={aria}
        className="block h-auto w-full max-w-[520px]"
      >
        <text x={264} y={11} textAnchor="middle" fontSize={11.5} fontWeight={600} fill="#374151">
          Parent 1 passes
        </text>
        <text x={186} y={26} textAnchor="middle" fontSize={12} fontWeight={700} fill="#111827">
          Variant A
        </text>
        <text x={186} y={40} textAnchor="middle" fontSize={11} fontFamily="monospace" fill="#374151">
          {labelA}
        </text>
        <text x={350} y={26} textAnchor="middle" fontSize={12} fontWeight={700} fill="#111827">
          Normal
        </text>
        <text x={52} y={42} textAnchor="middle" fontSize={11.5} fontWeight={600} fill="#374151">
          Parent 2 passes
        </text>
        <text x={52} y={76} textAnchor="middle" fontSize={12} fontWeight={700} fill="#111827">
          Variant B
        </text>
        <text x={52} y={90} textAnchor="middle" fontSize={11} fontFamily="monospace" fill="#374151">
          {labelB}
        </text>
        <text x={52} y={148} textAnchor="middle" fontSize={12} fontWeight={700} fill="#111827">
          Normal
        </text>
        {result.cells.map((cell, index) => (
          <SvgCell
            key={index}
            cell={cell}
            x={108 + (index % 2) * 164}
            y={48 + Math.floor(index / 2) * 72}
            w={156}
            h={66}
            lines={splitLabel(cell)}
          />
        ))}
      </svg>
      <figcaption className="text-xs text-gray-600">
        Columns: what Parent 1 passes · Rows: what Parent 2 passes
      </figcaption>
    </figure>
  );
}
