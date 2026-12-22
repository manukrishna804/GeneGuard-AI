import type { FindingVariant } from '../../types/consanguinity';

export const OUTCOME_TOLERANCE = 1e-6;
export type OutcomeKey = 'affected' | 'carrier' | 'unaffected';
export type OutcomeLetter = 'A' | 'C' | 'U';
export type GenotypeKey = 'hom_ref' | 'het' | 'hom_alt';
export type Gamete = 'N' | 'V';
export type AllelePair = 'NN' | 'NV' | 'VV';

export interface OutcomeMeta {
  key: OutcomeKey;
  letter: OutcomeLetter;
  label: string;
}

export const OUTCOME_META: Record<OutcomeKey, OutcomeMeta> = {
  affected: { key: 'affected', letter: 'A', label: 'Affected' },
  carrier: { key: 'carrier', letter: 'C', label: 'Carrier' },
  unaffected: { key: 'unaffected', letter: 'U', label: 'Unaffected' },
};

export interface DiagramCell {
  genotype: string;
  outcome: OutcomeKey;
  letter: OutcomeLetter;
  label: string;
  rowGamete?: Gamete | 'X' | 'Y';
  colGamete?: Gamete;
}

export interface PunnettResult {
  parent1Gametes: [Gamete, Gamete];
  parent2Gametes: [Gamete, Gamete];
  cells: DiagramCell[];
  tallies: Record<GenotypeKey, number>;
}

const GAMETES: Partial<Record<string, [Gamete, Gamete]>> = {
  hom_ref: ['N', 'N'],
  het: ['N', 'V'],
  hom_alt: ['V', 'V'],
};

const PAIR_GENOTYPE: Record<AllelePair, GenotypeKey> = {
  NN: 'hom_ref',
  NV: 'het',
  VV: 'hom_alt',
};

function closeEnough(actual: number | null | undefined, expected: number): boolean {
  return (
    typeof actual === 'number' &&
    Number.isFinite(actual) &&
    Math.abs(actual - expected) <= OUTCOME_TOLERANCE
  );
}

function combine(a: Gamete, b: Gamete): AllelePair {
  if (a === 'N' && b === 'N') return 'NN';
  if (a === 'V' && b === 'V') return 'VV';
  return 'NV';
}

function makeCell(genotype: string, outcome: OutcomeKey): DiagramCell {
  const meta = OUTCOME_META[outcome];
  return {
    genotype,
    outcome,
    letter: meta.letter,
    label: meta.label,
  };
}

function autosomalOutcome(
  mode: 'autosomal_recessive' | 'autosomal_dominant',
  genotype: GenotypeKey,
): OutcomeKey {
  if (mode === 'autosomal_recessive') {
    if (genotype === 'hom_alt') return 'affected';
    if (genotype === 'het') return 'carrier';
    return 'unaffected';
  }
  return genotype === 'hom_ref' ? 'unaffected' : 'affected';
}

function femaleXOutcome(
  mode: 'x_linked_recessive' | 'x_linked_dominant',
  genotype: GenotypeKey,
): OutcomeKey {
  if (mode === 'x_linked_recessive') {
    if (genotype === 'hom_alt') return 'affected';
    if (genotype === 'het') return 'carrier';
    return 'unaffected';
  }
  return genotype === 'hom_ref' ? 'unaffected' : 'affected';
}

export interface ProbabilityInput {
  affected_probability?: number | null;
  carrier_probability?: number | null;
  unaffected_probability?: number | null;
  genotype_probabilities?: Record<string, number> | null;
}

export function buildPunnett(input: {
  inheritance?: string | null;
  parent1Genotype?: string | null;
  parent2Genotype?: string | null;
  probabilities?: ProbabilityInput | null;
}): PunnettResult | null {
  const mode = input.inheritance;
  if (mode !== 'autosomal_recessive' && mode !== 'autosomal_dominant') {
    return null;
  }
  const gam1 = input.parent1Genotype ? GAMETES[input.parent1Genotype] : undefined;
  const gam2 = input.parent2Genotype ? GAMETES[input.parent2Genotype] : undefined;
  if (!gam1 || !gam2) return null;

  const counts: Record<GenotypeKey, number> = { hom_ref: 0, het: 0, hom_alt: 0 };
  const cells: DiagramCell[] = [];
  for (const row of gam2) {
    for (const col of gam1) {
      const pair = combine(col, row);
      const genotype = PAIR_GENOTYPE[pair];
      counts[genotype] += 1;
      cells.push({
        ...makeCell(pair, autosomalOutcome(mode, genotype)),
        rowGamete: row,
        colGamete: col,
      });
    }
  }

  const expectedAffected =
    (mode === 'autosomal_recessive'
      ? counts.hom_alt
      : counts.het + counts.hom_alt) / 4;
  const expectedCarrier =
    (mode === 'autosomal_recessive' ? counts.het : 0) / 4;
  const expectedUnaffected = counts.hom_ref / 4;
  const probabilities = input.probabilities;
  if (!probabilities) return null;
  if (
    !closeEnough(probabilities.affected_probability, expectedAffected) ||
    !closeEnough(probabilities.carrier_probability, expectedCarrier) ||
    !closeEnough(probabilities.unaffected_probability, expectedUnaffected)
  ) {
    return null;
  }
  const genotypeProbabilities = probabilities.genotype_probabilities;
  if (genotypeProbabilities) {
    for (const key of ['hom_ref', 'het', 'hom_alt'] as const) {
      if (
        key in genotypeProbabilities &&
        !closeEnough(genotypeProbabilities[key], counts[key] / 4)
      ) {
        return null;
      }
    }
  }
  return {
    parent1Gametes: gam1,
    parent2Gametes: gam2,
    cells,
    tallies: counts,
  };
}

export interface XLinkedResult {
  motherGametes: [Gamete, Gamete];
  fatherAllele: Gamete;
  daughters: DiagramCell[];
  sons: DiagramCell[];
  tallies: {
    daughter: Record<GenotypeKey, number>;
    son: Record<'hemi_ref' | 'hemi_alt', number>;
  };
}

export function buildXLinkedSquares(input: {
  inheritance?: string | null;
  motherGenotype?: string | null;
  fatherGenotype?: string | null;
  byOffspringSex?: Record<string, Record<string, number>> | null;
}): XLinkedResult | null {
  const mode = input.inheritance;
  if (mode !== 'x_linked_recessive' && mode !== 'x_linked_dominant') {
    return null;
  }
  const motherGametes = input.motherGenotype
    ? GAMETES[input.motherGenotype]
    : undefined;
  if (!motherGametes) return null;
  let fatherAllele: Gamete | null = null;
  if (input.fatherGenotype === 'hemi_ref') fatherAllele = 'N';
  else if (input.fatherGenotype === 'hemi_alt') fatherAllele = 'V';
  if (!fatherAllele) return null;

  const female = input.byOffspringSex?.female;
  const male = input.byOffspringSex?.male;
  if (!female || !male) return null;

  const daughterCounts: Record<GenotypeKey, number> = {
    hom_ref: 0,
    het: 0,
    hom_alt: 0,
  };
  const daughters: DiagramCell[] = motherGametes.map((motherAllele) => {
    const pair = combine(motherAllele, fatherAllele as Gamete);
    const genotype = PAIR_GENOTYPE[pair];
    daughterCounts[genotype] += 1;
    return {
      ...makeCell(pair, femaleXOutcome(mode, genotype)),
      rowGamete: 'X',
      colGamete: motherAllele,
    };
  });

  const sonCounts: Record<'hemi_ref' | 'hemi_alt', number> = {
    hemi_ref: 0,
    hemi_alt: 0,
  };
  const sons: DiagramCell[] = motherGametes.map((motherAllele) => {
    const key = motherAllele === 'V' ? 'hemi_alt' : 'hemi_ref';
    sonCounts[key] += 1;
    return {
      ...makeCell(
        motherAllele,
        key === 'hemi_alt' ? 'affected' : 'unaffected',
      ),
      rowGamete: 'Y',
      colGamete: motherAllele,
    };
  });

  for (const key of ['hom_ref', 'het', 'hom_alt'] as const) {
    if (
      typeof female[key] !== 'number' ||
      !closeEnough(female[key], daughterCounts[key] / 2)
    ) {
      return null;
    }
  }
  for (const key of ['hemi_ref', 'hemi_alt'] as const) {
    if (
      typeof male[key] !== 'number' ||
      !closeEnough(male[key], sonCounts[key] / 2)
    ) {
      return null;
    }
  }
  return {
    motherGametes,
    fatherAllele,
    daughters,
    sons,
    tallies: { daughter: daughterCounts, son: sonCounts },
  };
}

export interface CompoundHetResult {
  variantA: string;
  variantB: string;
  cells: DiagramCell[];
  tallies: { affected: number; carrier: number; unaffected: number };
}

function shortVariantLabel(
  variant: FindingVariant | undefined,
  fallback: string,
): string {
  const raw = (variant?.variant_name || variant?.variant_id || '').trim() || fallback;
  return raw.length > 24 ? `${raw.slice(0, 23)}…` : raw;
}

function isHeterozygous(value: string | null | undefined): boolean {
  return (
    typeof value === 'string' &&
    /heterozygous|\bhet\b/i.test(value)
  );
}

export function buildCompoundHet(input: {
  findingType?: string | null;
  inheritance?: string | null;
  parent1Genotype?: string | null;
  parent2Genotype?: string | null;
  parent1Variants?: FindingVariant[] | null;
  parent2Variants?: FindingVariant[] | null;
  affectedProbability?: number | null;
  carrierProbability?: number | null;
  unaffectedProbability?: number | null;
}): CompoundHetResult | null {
  if (input.findingType !== 'same_gene_different_variant') return null;
  if (input.inheritance !== 'autosomal_recessive') return null;
  const variantA = input.parent1Variants?.[0];
  const variantB = input.parent2Variants?.[0];
  if (!variantA || !variantB) return null;
  if (
    variantA.zygosity !== 'heterozygous' ||
    variantB.zygosity !== 'heterozygous' ||
    !isHeterozygous(input.parent1Genotype) ||
    !isHeterozygous(input.parent2Genotype)
  ) {
    return null;
  }
  if (
    !closeEnough(input.affectedProbability, 0.25) ||
    !closeEnough(input.carrierProbability, 0.5) ||
    !closeEnough(input.unaffectedProbability, 0.25)
  ) {
    return null;
  }
  const cells: DiagramCell[] = [
    {
      genotype: 'variant A + variant B',
      outcome: 'affected',
      letter: 'A',
      label: 'A + B: both variants (affected)',
    },
    {
      genotype: 'variant B',
      outcome: 'carrier',
      letter: 'C',
      label: 'B only: carrier',
    },
    {
      genotype: 'variant A',
      outcome: 'carrier',
      letter: 'C',
      label: 'A only: carrier',
    },
    {
      genotype: 'neither variant',
      outcome: 'unaffected',
      letter: 'U',
      label: 'neither: unaffected',
    },
  ];
  return {
    variantA: shortVariantLabel(variantA, 'Variant A'),
    variantB: shortVariantLabel(variantB, 'Variant B'),
    cells,
    tallies: { affected: 1, carrier: 2, unaffected: 1 },
  };
}

export function buildMitochondrial(input: {
  inheritance?: string | null;
  transmissionProbability?: number | null;
}): { transmission: number } | null {
  if (input.inheritance !== 'mitochondrial') return null;
  const value = input.transmissionProbability;
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  return { transmission: value };
}
