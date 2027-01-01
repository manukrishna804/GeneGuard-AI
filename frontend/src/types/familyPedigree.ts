export type Sex = 'male' | 'female' | 'unknown';
export type AffectedStatus = 'affected' | 'unaffected' | 'unknown';

export interface PatientSummary {
  id: number;
  full_name: string;
  age?: number | null;
  gender?: string | null;
  email?: string | null;
}

export interface FamilyMember {
  id: number;
  patient_id: number;
  name: string;
  sex: Sex;
  affected_status: AffectedStatus;
  is_proband: boolean;
  mother_id: number | null;
  father_id: number | null;
}

export interface Pedigree {
  id: number;
  patient_id: number;
  condition_name: string;
  members: FamilyMember[];
}

export interface FamilyMemberInput {
  name: string;
  sex: Sex;
  affected_status: AffectedStatus;
  is_proband: boolean;
  mother_id: number | null;
  father_id: number | null;
}

export type PatternName =
  | 'autosomal_dominant'
  | 'autosomal_recessive'
  | 'x_linked_recessive'
  | 'x_linked_dominant';

export type PatternResult = 'unlikely' | 'possible' | 'insufficient_information';

export interface AnalysisObservation {
  rule: string;
  member_ids: number[];
}

export interface PatternAnalysis {
  result: PatternResult;
  supporting_observations: AnalysisObservation[];
  opposing_observations: AnalysisObservation[];
}

export interface PedigreeAnalysis {
  condition_name: string;
  member_count: number;
  patterns: Record<PatternName, PatternAnalysis>;
  limitation_note: string;
}
