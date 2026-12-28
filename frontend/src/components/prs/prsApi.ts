import type { PRSResponse } from './prsTypes';

export interface CalculatePrsParams {
  patientId: string;
  vcf: File;
  signal?: AbortSignal;
}

/**
 * Single request entry point for PRS calculation.
 * Relative URL only: Vite proxies /api to the backend in development.
 */
export async function calculatePrsRequest({
  patientId,
  vcf,
  signal,
}: CalculatePrsParams): Promise<PRSResponse> {
  const formData = new FormData();
  formData.append('patient_id', patientId.trim());
  formData.append('vcf', vcf);

  // Add auth headers here when the PRS endpoint requires them.
  const response = await fetch('/api/v1/prs/calculate', {
    method: 'POST',
    body: formData,
    signal,
  });

  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const detail =
      errorBody && typeof errorBody.detail === 'string'
        ? errorBody.detail
        : `Server returned ${response.status}`;

    if (response.status === 400) {
      throw new Error(`Bad request: ${detail}`);
    }
    if (response.status === 404) {
      throw new Error(`Not found: ${detail}`);
    }
    if (response.status === 500) {
      throw new Error(`PRS calculation failed: ${detail}`);
    }
    throw new Error(`Server error (${response.status}): ${detail}`);
  }

  return (await response.json()) as PRSResponse;
}
