import type {
  FamilyMember,
  FamilyMemberInput,
  PatientSummary,
  Pedigree,
  PedigreeAnalysis,
} from '../types/familyPedigree';

export const FAMILY_PEDIGREE_API_BASE = '/api/v1/family_pedigree';
const PATIENTS_API_BASE = '/api/v1/patients/';

export type FamilyPedigreeErrorKind =
  | 'validation'
  | 'conflict'
  | 'not_found'
  | 'server'
  | 'network'
  | 'aborted';

export class FamilyPedigreeApiError extends Error {
  readonly kind: FamilyPedigreeErrorKind;
  readonly status: number | null;
  readonly detail?: string;

  constructor(init: {
    kind: FamilyPedigreeErrorKind;
    message: string;
    status?: number | null;
    detail?: string;
  }) {
    super(init.message);
    this.name = 'FamilyPedigreeApiError';
    this.kind = init.kind;
    this.status = init.status ?? null;
    this.detail = init.detail;
  }
}

export interface PedigreeRequestOptions {
  token?: string | null;
  signal?: AbortSignal;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isAbortError(error: unknown): boolean {
  if (error instanceof DOMException && error.name === 'AbortError') {
    return true;
  }
  return error instanceof Error && error.name === 'AbortError';
}

export function isFamilyPedigreeAbortError(error: unknown): boolean {
  return (
    isAbortError(error) ||
    (error instanceof FamilyPedigreeApiError && error.kind === 'aborted')
  );
}

function authHeaders(token?: string | null): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function normalizeDetail(raw: unknown): string | undefined {
  if (typeof raw === 'string') {
    const trimmed = raw.trim();
    return trimmed || undefined;
  }
  if (Array.isArray(raw)) {
    const messages = raw
      .map((item) => {
        if (typeof item === 'string') {
          return item;
        }
        if (isRecord(item) && typeof item.msg === 'string') {
          return item.msg;
        }
        return null;
      })
      .filter((item): item is string => item !== null && item.trim() !== '');
    return messages.length > 0 ? messages.join('; ') : undefined;
  }
  return undefined;
}

async function readErrorDetail(response: Response): Promise<string | undefined> {
  try {
    const text = await response.text();
    if (!text.trim()) {
      return undefined;
    }
    let parsed: unknown;
    try {
      parsed = JSON.parse(text) as unknown;
    } catch {
      return undefined;
    }
    if (!isRecord(parsed)) {
      return undefined;
    }
    return normalizeDetail(parsed.detail);
  } catch {
    return undefined;
  }
}

async function raiseHttpError(
  response: Response,
  fallbacks: {
    conflict: string;
    validation: string;
    notFound: string;
    server: string;
  },
): Promise<never> {
  const detail = await readErrorDetail(response);
  const status = response.status;

  if (status === 409) {
    throw new FamilyPedigreeApiError({
      kind: 'conflict',
      status,
      detail,
      message: detail ?? fallbacks.conflict,
    });
  }
  if (status === 422) {
    throw new FamilyPedigreeApiError({
      kind: 'validation',
      status,
      detail,
      message: detail ?? fallbacks.validation,
    });
  }
  if (status === 404) {
    throw new FamilyPedigreeApiError({
      kind: 'not_found',
      status,
      detail,
      message: detail ?? fallbacks.notFound,
    });
  }
  throw new FamilyPedigreeApiError({
    kind: 'server',
    status,
    detail,
    message: status >= 500 ? fallbacks.server : (detail ?? fallbacks.server),
  });
}

function mapTransportError(error: unknown, fallbackMessage: string): FamilyPedigreeApiError {
  if (error instanceof FamilyPedigreeApiError) {
    return error;
  }
  if (isAbortError(error)) {
    return new FamilyPedigreeApiError({
      kind: 'aborted',
      message: 'Request cancelled.',
      detail: 'Request cancelled.',
    });
  }
  return new FamilyPedigreeApiError({
    kind: 'network',
    message: fallbackMessage,
    detail: error instanceof Error ? error.message : undefined,
  });
}

async function requestJson<T>(
  url: string,
  init: {
    method: string;
    body?: string;
  },
  options: PedigreeRequestOptions & {
    fallbackMessage: string;
    fallbacks: {
      conflict: string;
      validation: string;
      notFound: string;
      server: string;
    };
  },
): Promise<T> {
  try {
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...authHeaders(options.token),
    };
    if (init.body !== undefined) {
      headers['Content-Type'] = 'application/json';
    }
    const response = await fetch(url, {
      method: init.method,
      headers,
      body: init.body,
      signal: options.signal,
    });
    if (!response.ok) {
      await raiseHttpError(response, options.fallbacks);
    }
    return (await response.json()) as T;
  } catch (error) {
    throw mapTransportError(error, options.fallbackMessage);
  }
}

export async function listPatients(
  options: PedigreeRequestOptions = {},
): Promise<PatientSummary[]> {
  return requestJson<PatientSummary[]>(
    PATIENTS_API_BASE,
    { method: 'GET' },
    {
      ...options,
      fallbackMessage: 'Unable to reach the patient service.',
      fallbacks: {
        conflict: 'The patient request conflicts with existing data.',
        validation: 'The patient request was invalid.',
        notFound: 'Patients could not be found.',
        server: 'Patients could not be loaded.',
      },
    },
  );
}

export async function fetchPedigree(
  patientId: number,
  options: PedigreeRequestOptions = {},
): Promise<Pedigree | null> {
  const url = `${FAMILY_PEDIGREE_API_BASE}/patients/${patientId}`;
  try {
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...authHeaders(options.token),
    };
    const response = await fetch(url, {
      method: 'GET',
      headers,
      signal: options.signal,
    });
    if (response.status === 404) {
      return null;
    }
    if (!response.ok) {
      await raiseHttpError(response, {
        conflict: 'Pedigree data conflicts with existing data.',
        validation: 'Pedigree request was invalid.',
        notFound: 'Pedigree not found',
        server: 'Pedigree data could not be loaded.',
      });
    }
    return (await response.json()) as Pedigree;
  } catch (error) {
    throw mapTransportError(error, 'Unable to reach the pedigree service.');
  }
}

export async function updatePedigreeCondition(
  patientId: number,
  conditionName: string,
  options: PedigreeRequestOptions = {},
): Promise<Pedigree> {
  return requestJson<Pedigree>(
    `${FAMILY_PEDIGREE_API_BASE}/patients/${patientId}`,
    {
      method: 'PUT',
      body: JSON.stringify({ condition_name: conditionName }),
    },
    {
      ...options,
      fallbackMessage: 'Unable to reach the pedigree service.',
      fallbacks: {
        conflict: 'Condition update conflicts with existing data.',
        validation: 'The condition name is invalid.',
        notFound: 'Patient not found',
        server: 'Condition could not be saved.',
      },
    },
  );
}

export async function fetchPedigreeAnalysis(
  patientId: number,
  options: PedigreeRequestOptions = {},
): Promise<PedigreeAnalysis> {
  return requestJson<PedigreeAnalysis>(
    `${FAMILY_PEDIGREE_API_BASE}/patients/${patientId}/analysis`,
    { method: 'GET' },
    {
      ...options,
      fallbackMessage: 'Unable to reach the pedigree service.',
      fallbacks: {
        conflict: 'Analysis request conflicts with existing data.',
        validation: 'Analysis request was invalid.',
        notFound: 'Pedigree not found',
        server: 'Inheritance analysis could not be loaded.',
      },
    },
  );
}

export async function createFamilyMember(
  patientId: number,
  payload: FamilyMemberInput,
  options: PedigreeRequestOptions = {},
): Promise<FamilyMember> {
  return requestJson<FamilyMember>(
    `${FAMILY_PEDIGREE_API_BASE}/patients/${patientId}/members`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
    {
      ...options,
      fallbackMessage: 'Unable to reach the pedigree service.',
      fallbacks: {
        conflict: 'A family member conflict occurred.',
        validation: 'Invalid family member data',
        notFound: 'Patient not found',
        server: 'Family member could not be added.',
      },
    },
  );
}

export async function updateFamilyMember(
  patientId: number,
  memberId: number,
  payload: FamilyMemberInput,
  options: PedigreeRequestOptions = {},
): Promise<FamilyMember> {
  return requestJson<FamilyMember>(
    `${FAMILY_PEDIGREE_API_BASE}/patients/${patientId}/members/${memberId}`,
    {
      method: 'PATCH',
      body: JSON.stringify(payload),
    },
    {
      ...options,
      fallbackMessage: 'Unable to reach the pedigree service.',
      fallbacks: {
        conflict: 'A family member conflict occurred.',
        validation: 'Invalid family member data',
        notFound: 'Family member not found',
        server: 'Family member could not be updated.',
      },
    },
  );
}

export async function deleteFamilyMember(
  patientId: number,
  memberId: number,
  options: PedigreeRequestOptions = {},
): Promise<void> {
  const url = `${FAMILY_PEDIGREE_API_BASE}/patients/${patientId}/members/${memberId}`;
  try {
    const response = await fetch(url, {
      method: 'DELETE',
      headers: {
        Accept: 'application/json',
        ...authHeaders(options.token),
      },
      signal: options.signal,
    });
    if (!response.ok) {
      await raiseHttpError(response, {
        conflict: 'Family member deletion conflicts with existing data.',
        validation: 'Family member deletion request was invalid.',
        notFound: 'Family member not found',
        server: 'Family member could not be deleted.',
      });
    }
  } catch (error) {
    throw mapTransportError(error, 'Unable to reach the pedigree service.');
  }
}
