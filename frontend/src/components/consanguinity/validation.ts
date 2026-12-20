import type {
  AssessmentFormValues,
  ConfirmedValue,
  FamilyHistoryFormEntry,
  FamilyHistoryPayload,
  FieldErrors,
  ParentId,
  PreviousChildFormEntry,
  PreviousChildPayload,
} from '../../types/consanguinity';
export const MAX_AFFECTED_RELATIVES = 200;
export const MAX_FAMILY_TEXT_LENGTH = 200;
export const MAX_RELATIONSHIP_NOTES_LENGTH = 200;
export const MAX_GENE_SYMBOL_LENGTH = 30;
export const MAX_NEGATIVE_GENES = 500;
export const MAX_POPULATION_LENGTH = 50;
export const MAX_HISTORY_BYTES = 100 * 1024;
export const DEFAULT_MAX_VCF_MB = 50;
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
export function addGeneToInput(raw: string, gene: string): string {
  const symbol = gene.trim().toUpperCase();
  if (!symbol) return raw;
  const genes = previewGeneInput(raw);
  if (!genes.includes(symbol)) genes.push(symbol);
  return genes.join(', ');
}
export function removeGeneFromInput(raw: string, gene: string): string {
  const symbol = gene.trim().toUpperCase();
  return previewGeneInput(raw)
    .filter((item) => item !== symbol)
    .join(', ');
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
  const limit =
    Number.isFinite(maxVcfMb) && maxVcfMb > 0 ? maxVcfMb : DEFAULT_MAX_VCF_MB;
  const maxBytes = Math.floor(limit * 1024 * 1024);
  if (file.size > maxBytes) {
    return `${label} exceeds the maximum upload size of ${limit} MB.`;
  }
  return undefined;
}
function parseOptionalFinite(
  raw: string,
):
  | { empty: true }
  | { empty: false; value: number }
  | { empty: false; invalid: true } {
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
function cleanOptional(value: string): string | undefined {
  const trimmed = value.trim();
  return trimmed ? trimmed : undefined;
}
function confirmationPayload(
  value: ConfirmedValue,
): { genetically_confirmed?: boolean } {
  if (value === 'unknown') {
    return {};
  }
  return { genetically_confirmed: value === 'yes' };
}
export function serializeFamilyHistory(
  entries: FamilyHistoryFormEntry[],
): FamilyHistoryPayload[] {
  return entries.map((entry) => {
    const payload: FamilyHistoryPayload = {
      relationship: entry.relationship.trim(),
      health_status: 'affected',
    };
    const condition = cleanOptional(entry.condition);
    const gene = cleanOptional(entry.gene)?.toUpperCase();
    if (condition) payload.condition = condition;
    if (gene) payload.gene = gene;
    return { ...payload, ...confirmationPayload(entry.genetically_confirmed) };
  });
}
export function serializePreviousChildren(
  entry: PreviousChildFormEntry,
): PreviousChildPayload[] {
  if (!entry.enabled) {
    return [];
  }
  const payload: PreviousChildPayload = {
    affected: true,
    status: 'affected',
  };
  const condition = cleanOptional(entry.condition);
  const gene = cleanOptional(entry.gene)?.toUpperCase();
  if (condition) payload.condition = condition;
  if (gene) payload.gene = gene;
  return [{ ...payload, ...confirmationPayload(entry.genetically_confirmed) }];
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
  if (form.familyHistory.length > MAX_AFFECTED_RELATIVES) {
    fields.familyHistory = `Affected relatives supports at most ${MAX_AFFECTED_RELATIVES} entries.`;
  }
  form.familyHistory.forEach((entry, index) => {
    const prefix = `familyHistory.${index}`;
    if (!entry.relationship.trim()) {
      fields[`${prefix}.relationship`] = 'Relationship is required.';
    }
    validateTextLength(
      entry.relationship,
      fields,
      `${prefix}.relationship`,
      'Relationship',
    );
    validateTextLength(entry.condition, fields, `${prefix}.condition`, 'Condition');
    validateTextLength(entry.gene, fields, `${prefix}.gene`, 'Gene');
  });
  if (form.previousChild.enabled) {
    validateTextLength(
      form.previousChild.condition,
      fields,
      'previousChild.condition',
      'Condition',
    );
    validateTextLength(
      form.previousChild.gene,
      fields,
      'previousChild.gene',
      'Gene',
    );
  }
  const familyBytes = new TextEncoder().encode(
    JSON.stringify(serializeFamilyHistory(form.familyHistory)),
  ).length;
  if (familyBytes > MAX_HISTORY_BYTES) {
    fields.familyHistory = 'Affected relatives must not exceed 100 KB.';
  }
  const childBytes = new TextEncoder().encode(
    JSON.stringify(serializePreviousChildren(form.previousChild)),
  ).length;
  if (childBytes > MAX_HISTORY_BYTES) {
    fields.previousChild = 'Previous child must not exceed 100 KB.';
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
    JSON.stringify(serializePreviousChildren(form.previousChild)),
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
