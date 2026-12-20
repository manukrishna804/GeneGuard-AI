import type {
  AssessmentFormValues,
  FamilyHistoryFormEntry,
  FamilyHistoryPayload,
  FieldErrors,
  ParentId,
  PreviousChildFormEntry,
  PreviousChildPayload,
} from '../../types/consanguinity';

export const MAX_AFFECTED_RELATIVES = 200;
export const MAX_PREVIOUS_CHILDREN = 50;
export const MAX_FAMILY_TEXT_LENGTH = 200;
export const MAX_RELATIONSHIP_NOTES_LENGTH = 200;
export const MAX_GENE_SYMBOL_LENGTH = 30;
export const MAX_NEGATIVE_GENES = 500;
export const MAX_POPULATION_LENGTH = 50;
export const MAX_HISTORY_BYTES = 100 * 1024;
export const DEFAULT_MAX_VCF_MB = 50;
export const MIN_ROH_MIN_LENGTH_MB = 0.5;
export const MAX_ROH_MIN_LENGTH_MB = 10;
export const MIN_ROH_MIN_SITES = 5;
export const MAX_ROH_MIN_SITES = 1000;

const GENE_SYMBOL_PATTERN = /^[A-Z0-9._-]+$/;
const POPULATION_PATTERN = /^[A-Za-z0-9 _-]+$/;
const GENE_DELIMITER_PATTERN = /[,;\s]+/;
const DECIMAL_PATTERN = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/;

export interface VcfFilePair {
  parent1: File | null;
  parent2: File | null;
}

export function previewGeneInput(raw: string): string[] {
  const normalized: string[] = [];
  const seen = new Set<string>();
  for (const item of raw.split(GENE_DELIMITER_PATTERN)) {
    const symbol = item.trim().toUpperCase();
    if (!symbol || seen.has(symbol)) {
      continue;
    }
    seen.add(symbol);
    normalized.push(symbol);
  }
  return normalized;
}

export function validateGeneInput(
  raw: string,
  fieldLabel: string,
): string | undefined {
  const genes = previewGeneInput(raw);
  if (genes.length > MAX_NEGATIVE_GENES) {
    return `${fieldLabel} supports at most ${MAX_NEGATIVE_GENES} genes.`;
  }
  for (const symbol of genes) {
    if (symbol.length > MAX_GENE_SYMBOL_LENGTH) {
      return `${fieldLabel} contains a gene symbol longer than ${MAX_GENE_SYMBOL_LENGTH} characters.`;
    }
    if (!GENE_SYMBOL_PATTERN.test(symbol)) {
      return `${fieldLabel} contains an invalid gene symbol: "${symbol.slice(0, 30)}". Use letters, digits, ".", "_", or "-".`;
    }
  }
  return undefined;
}

export function validateVcfFile(
  file: File | null,
  label: string,
  maxVcfMb: number,
): string | undefined {
  if (!file) {
    return `${label} is required.`;
  }
  const lowered = file.name.trim().toLowerCase();
  if (!lowered.endsWith('.vcf') && !lowered.endsWith('.vcf.gz')) {
    return `${label} must have a .vcf or .vcf.gz filename.`;
  }
  if (file.size === 0) {
    return `${label} file is empty.`;
  }
  const limit = Number.isFinite(maxVcfMb) && maxVcfMb > 0 ? maxVcfMb : DEFAULT_MAX_VCF_MB;
  const maxBytes = Math.floor(limit * 1024 * 1024);
  if (file.size > maxBytes) {
    return `${label} exceeds the maximum upload size of ${limit} MB.`;
  }
  return undefined;
}

function parseOptionalFinite(
  raw: string,
): { empty: true } | { empty: false; value: number } | { empty: false; invalid: true } {
  const token = raw.trim();
  if (!token) {
    return { empty: true };
  }
  if (!DECIMAL_PATTERN.test(token)) {
    return { empty: false, invalid: true };
  }
  const value = Number(token);
  if (!Number.isFinite(value)) {
    return { empty: false, invalid: true };
  }
  return { empty: false, value };
}

function validateOptionalNonNegativeInteger(
  raw: string,
  fields: FieldErrors,
  key: string,
  label: string,
): void {
  const token = raw.trim();
  if (!token) {
    return;
  }
  if (!/^[+-]?\d+$/.test(token)) {
    fields[key] = `${label} must be a non-negative integer.`;
    return;
  }
  const value = Number(token);
  if (!Number.isSafeInteger(value) || value < 0) {
    fields[key] = `${label} must be a non-negative integer.`;
  }
}

function validateTextLength(
  value: string,
  fields: FieldErrors,
  key: string,
  label: string,
): void {
  if (value.trim().length > MAX_FAMILY_TEXT_LENGTH) {
    fields[key] = `${label} must not exceed ${MAX_FAMILY_TEXT_LENGTH} characters.`;
  }
}

function validateFamilyEntry(
  entry: FamilyHistoryFormEntry,
  index: number,
  fields: FieldErrors,
): void {
  const prefix = `familyHistory.${index}`;
  if (!entry.relationship.trim()) {
    fields[`${prefix}.relationship`] = 'Relationship is required.';
  }
  const entries: Array<[keyof FamilyHistoryFormEntry, string]> = [
    ['relationship', 'Relationship'],
    ['condition', 'Condition'],
    ['known_variant', 'Known variant'],
    ['inheritance_pattern', 'Inheritance pattern'],
    ['notes', 'Notes'],
    ['gene', 'Gene'],
    ['variant', 'Variant'],
  ];
  for (const [field, label] of entries) {
    validateTextLength(entry[field], fields, `${prefix}.${field}`, label);
  }
}

function validateChildEntry(
  entry: PreviousChildFormEntry,
  index: number,
  fields: FieldErrors,
): void {
  const prefix = `previousChildren.${index}`;
  const entries: Array<[keyof PreviousChildFormEntry, string]> = [
    ['condition', 'Condition'],
    ['known_variant', 'Known variant'],
    ['notes', 'Notes'],
    ['gene', 'Gene'],
    ['variant', 'Variant'],
  ];
  for (const [field, label] of entries) {
    validateTextLength(entry[field], fields, `${prefix}.${field}`, label);
  }
}

function cleanOptional(value: string): string | undefined {
  const trimmed = value.trim();
  return trimmed ? trimmed : undefined;
}

export function serializeFamilyHistory(
  entries: FamilyHistoryFormEntry[],
): FamilyHistoryPayload[] {
  return entries.map((entry) => {
    const payload: FamilyHistoryPayload = {
      relationship: entry.relationship.trim(),
      sex: entry.sex,
      health_status: entry.health_status,
      side: entry.side,
      of_parent: entry.of_parent,
    };
    const condition = cleanOptional(entry.condition);
    const knownVariant = cleanOptional(entry.known_variant);
    const inheritancePattern = cleanOptional(entry.inheritance_pattern);
    const notes = cleanOptional(entry.notes);
    const gene = cleanOptional(entry.gene);
    const variant = cleanOptional(entry.variant);
    if (condition) payload.condition = condition;
    if (knownVariant) payload.known_variant = knownVariant;
    if (inheritancePattern) payload.inheritance_pattern = inheritancePattern;
    if (notes) payload.notes = notes;
    if (gene) payload.gene = gene;
    if (variant) payload.variant = variant;
    if (entry.genetically_confirmed !== 'unknown') {
      payload.genetically_confirmed = entry.genetically_confirmed === 'yes';
    }
    return payload;
  });
}

export function serializePreviousChildren(
  entries: PreviousChildFormEntry[],
): PreviousChildPayload[] {
  return entries.map((entry) => {
    const payload: PreviousChildPayload = {
      affected: entry.status === 'affected',
      status: entry.status,
      outcome: entry.outcome,
      sex: entry.sex,
    };
    const condition = cleanOptional(entry.condition);
    const knownVariant = cleanOptional(entry.known_variant);
    const notes = cleanOptional(entry.notes);
    const gene = cleanOptional(entry.gene);
    const variant = cleanOptional(entry.variant);
    if (condition) payload.condition = condition;
    if (knownVariant) payload.known_variant = knownVariant;
    if (notes) payload.notes = notes;
    if (gene) payload.gene = gene;
    if (variant) payload.variant = variant;
    if (entry.genetically_confirmed !== 'unknown') {
      payload.genetically_confirmed = entry.genetically_confirmed === 'yes';
    }
    return payload;
  });
}

export function validateAssessmentInput(
  files: VcfFilePair,
  form: AssessmentFormValues,
  maxVcfMb: number,
): FieldErrors {
  const fields: FieldErrors = {};

  const parent1Error = validateVcfFile(files.parent1, 'Parent 1 VCF', maxVcfMb);
  if (parent1Error) fields.parent1_vcf = parent1Error;
  const parent2Error = validateVcfFile(files.parent2, 'Parent 2 VCF', maxVcfMb);
  if (parent2Error) fields.parent2_vcf = parent2Error;

  if (form.relationship === 'other') {
    if (form.relationshipNotes.trim().length > MAX_RELATIONSHIP_NOTES_LENGTH) {
      fields.relationshipNotes = `Relationship notes must not exceed ${MAX_RELATIONSHIP_NOTES_LENGTH} characters.`;
    }
    const coefficient = parseOptionalFinite(form.userInbreedingCoefficient);
    if (!coefficient.empty) {
      if ('invalid' in coefficient) {
        fields.userInbreedingCoefficient =
          'Inbreeding coefficient must be a number between 0 and 0.5.';
      } else if (coefficient.value < 0 || coefficient.value > 0.5) {
        fields.userInbreedingCoefficient =
          'Inbreeding coefficient must be between 0 and 0.5.';
      }
    }
  }

  const parent1Genes = validateGeneInput(
    form.parent1TestedNegativeGenes,
    'Parent 1 tested-negative genes',
  );
  if (parent1Genes) fields.parent1TestedNegativeGenes = parent1Genes;
  const parent2Genes = validateGeneInput(
    form.parent2TestedNegativeGenes,
    'Parent 2 tested-negative genes',
  );
  if (parent2Genes) fields.parent2TestedNegativeGenes = parent2Genes;

  const population = form.population.trim();
  if (population.length > MAX_POPULATION_LENGTH) {
    fields.population = `Population must not exceed ${MAX_POPULATION_LENGTH} characters.`;
  } else if (population && !POPULATION_PATTERN.test(population)) {
    fields.population =
      'Population may contain only letters, digits, spaces, hyphens, and underscores.';
  }

  const penetrance = parseOptionalFinite(form.penetrance);
  if (!penetrance.empty) {
    if ('invalid' in penetrance) {
      fields.penetrance = 'Penetrance must be a number between 0 and 1.';
    } else if (penetrance.value < 0 || penetrance.value > 1) {
      fields.penetrance = 'Penetrance must be between 0 and 1.';
    }
  }

  const rohLength = parseOptionalFinite(form.rohMinLengthMb);
  if (!rohLength.empty) {
    if ('invalid' in rohLength) {
      fields.rohMinLengthMb =
        'ROH minimum length must be a number between 0.5 and 10 Mb.';
    } else if (
      rohLength.value < MIN_ROH_MIN_LENGTH_MB ||
      rohLength.value > MAX_ROH_MIN_LENGTH_MB
    ) {
      fields.rohMinLengthMb = 'ROH minimum length must be between 0.5 and 10 Mb.';
    }
  }

  const rohSitesToken = form.rohMinSites.trim();
  if (rohSitesToken) {
    if (!/^[+-]?\d+$/.test(rohSitesToken)) {
      fields.rohMinSites = 'ROH minimum sites must be an integer between 5 and 1000.';
    } else {
      const value = Number(rohSitesToken);
      if (
        !Number.isSafeInteger(value) ||
        value < MIN_ROH_MIN_SITES ||
        value > MAX_ROH_MIN_SITES
      ) {
        fields.rohMinSites = 'ROH minimum sites must be between 5 and 1000.';
      }
    }
  }

  validateOptionalNonNegativeInteger(
    form.minDepth,
    fields,
    'minDepth',
    'Minimum read depth',
  );
  validateOptionalNonNegativeInteger(
    form.minGenotypeQuality,
    fields,
    'minGenotypeQuality',
    'Minimum genotype quality',
  );

  if (form.familyHistory.length > MAX_AFFECTED_RELATIVES) {
    fields.familyHistory = `Family history supports at most ${MAX_AFFECTED_RELATIVES} entries.`;
  }
  form.familyHistory.forEach((entry, index) => {
    validateFamilyEntry(entry, index, fields);
  });

  if (form.previousChildren.length > MAX_PREVIOUS_CHILDREN) {
    fields.previousChildren = `Previous children supports at most ${MAX_PREVIOUS_CHILDREN} entries.`;
  }
  form.previousChildren.forEach((entry, index) => {
    validateChildEntry(entry, index, fields);
  });

  const historyBytes = new TextEncoder().encode(
    JSON.stringify(serializeFamilyHistory(form.familyHistory)),
  ).length;
  if (historyBytes > MAX_HISTORY_BYTES) {
    fields.familyHistory = 'Family history must not exceed 100 KB.';
  }
  const childBytes = new TextEncoder().encode(
    JSON.stringify(serializePreviousChildren(form.previousChildren)),
  ).length;
  if (childBytes > MAX_HISTORY_BYTES) {
    fields.previousChildren = 'Previous children must not exceed 100 KB.';
  }

  return fields;
}

export function buildAssessmentFormData(
  files: { parent1: File; parent2: File },
  form: AssessmentFormValues,
): FormData {
  const data = new FormData();
  data.append('parent1_vcf', files.parent1);
  data.append('parent2_vcf', files.parent2);
  data.append('relationship', form.relationship);

  if (form.relationship === 'other') {
    const coefficient = form.userInbreedingCoefficient.trim();
    if (coefficient) {
      data.append('user_inbreeding_coefficient', coefficient);
    }
    const notes = form.relationshipNotes.trim();
    if (notes) {
      data.append('relationship_notes', notes);
    }
  }

  data.append(
    'family_history',
    JSON.stringify(serializeFamilyHistory(form.familyHistory)),
  );
  data.append(
    'previous_children',
    JSON.stringify(serializePreviousChildren(form.previousChildren)),
  );
  data.append('parent1_sex', form.parent1Sex);
  data.append('parent2_sex', form.parent2Sex);
  data.append(
    'parent1_tested_negative_genes',
    JSON.stringify(previewGeneInput(form.parent1TestedNegativeGenes)),
  );
  data.append(
    'parent2_tested_negative_genes',
    JSON.stringify(previewGeneInput(form.parent2TestedNegativeGenes)),
  );

  const population = form.population.trim();
  if (population) {
    data.append('population', population);
  }
  const penetrance = form.penetrance.trim();
  if (penetrance) {
    data.append('penetrance', penetrance);
  }
  data.append('parent1_sample', form.parent1Sample.trim());
  data.append('parent2_sample', form.parent2Sample.trim());
  data.append('require_pass', String(form.requirePass));
  const minDepth = form.minDepth.trim();
  if (minDepth) {
    data.append('min_depth', minDepth);
  }
  const minQuality = form.minGenotypeQuality.trim();
  if (minQuality) {
    data.append('min_genotype_quality', minQuality);
  }
  data.append('compute_roh', String(form.computeRoh));
  const rohLength = form.rohMinLengthMb.trim();
  if (rohLength) {
    data.append('roh_min_length_mb', rohLength);
  }
  const rohSites = form.rohMinSites.trim();
  if (rohSites) {
    data.append('roh_min_sites', rohSites);
  }
  return data;
}

export function parentFromError(
  parent: ParentId | undefined,
  message: string,
): ParentId | undefined {
  if (parent) {
    return parent;
  }
  const lowered = message.toLowerCase();
  if (lowered.includes('parent1')) return 'parent1';
  if (lowered.includes('parent2')) return 'parent2';
  return undefined;
}
