export interface PRSQC {
  total_model_variants?: number | null;
  matched_variants?: number | null;
  aligned_variants?: number | null;
  missing_variants?: number | null;
  coverage?: number | null;
  alignment_rate?: number | null;
  n_total?: number | null;
  n_matched?: number | null;
  n_scored?: number | null;
  weight_fraction?: number | null;
  model_truncated?: boolean | null;
  published_variant_count?: number | null;
  status?: string | null;
}

export interface PRSResult {
  disease: string;
  patient_id?: string;
  vcf_sample_id?: string;
  pgs_id?: string | null;
  model_name?: string | null;
  genome_build?: string | null;
  vcf_genome_build?: string | null;
  pgs_genome_build?: string | null;
  build_status?: string | null;
  warning?: string | null;
  message?: string | null;
  prs?: number | null;
  score_100?: number | null;
  score_100_status?: string | null;
  score_100_reference?: string | null;
  score_100_message?: string | null;
  excluded_ambiguous?: number | null;
  excluded_missing_gt?: number | null;
  excluded_unsupported?: number | null;
  excluded_non_autosomal?: number | null;
  excluded_invalid_gt?: number | null;
  scored_multiallelic?: number | null;
  excluded_multiallelic_ref_effect?: number | null;
  rsid_only_matches?: number | null;
  qc?: PRSQC | null;
  status?: string | null;
  error?: string | null;
  saved?: boolean | null;
  save_skipped_reason?: string | null;
}

export interface PRSResponse {
  patient_id: string;
  vcf_sample_id?: string;
  diseases_processed: number;
  results: PRSResult[];
}
