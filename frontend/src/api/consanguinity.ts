import type {
  AnnotationStatusResponse,
  Explanation,
  OffspringRiskAssessmentResponse,
  ParentId,
} from '../types/consanguinity';
export const CONSANGUINITY_API_BASE = '/api/v1/consanguinity';
export type ApiErrorKind =
  | 'validation'
  | 'too_large'
  | 'server'
  | 'network'
  | 'aborted';
export class ConsanguinityApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly detail?: string;
  readonly parent?: ParentId;
  readonly field?: string;
  constructor(init: {
    kind: ApiErrorKind;
    message: string;
    status?: number | null;
    detail?: string;
    parent?: ParentId;
    field?: string;
  }) {
    super(init.message);
    this.name = 'ConsanguinityApiError';
    this.kind = init.kind;
    this.status = init.status ?? null;
    this.detail = init.detail;
    this.parent = init.parent;
    this.field = init.field;
  }
}
function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
export function isAbortError(error: unknown): boolean {
  if (error instanceof DOMException && error.name === 'AbortError') {
    return true;
  }
  return error instanceof Error && error.name === 'AbortError';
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
interface ErrorPayload {
  detail?: string;
  parent?: ParentId;
  field?: string;
}
async function readErrorPayload(response: Response): Promise<ErrorPayload> {
  try {
    const text = await response.text();
    if (!text.trim()) {
      return {};
    }
    let parsed: unknown;
    try {
      parsed = JSON.parse(text) as unknown;
    } catch {
      return {};
    }
    if (!isRecord(parsed)) {
      return {};
    }
    const parent =
      parsed.parent === 'parent1' || parsed.parent === 'parent2'
        ? parsed.parent
        : undefined;
    const field =
      typeof parsed.field === 'string' && parsed.field.trim() !== ''
        ? parsed.field.trim()
        : undefined;
    return {
      detail: normalizeDetail(parsed.detail),
      parent,
      field,
    };
  } catch {
    return {};
  }
}
async function raiseHttpError(
  response: Response,
  options: { serverFallback: string; validationFallback: string },
): Promise<never> {
  const payload = await readErrorPayload(response);
  const status = response.status;
  const detail = payload.detail;
  if (status === 413) {
    throw new ConsanguinityApiError({
      kind: 'too_large',
      status,
      detail,
      parent: payload.parent,
      field: payload.field,
      message:
        detail ??
        'The file or request is too large to process.',
    });
  }
  if (status === 422) {
    throw new ConsanguinityApiError({
      kind: 'validation',
      status,
      detail,
      parent: payload.parent,
      field: payload.field,
      message: detail ?? options.validationFallback,
    });
  }
  if (status >= 500) {
    throw new ConsanguinityApiError({
      kind: 'server',
      status,
      detail,
      message: options.serverFallback,
    });
  }
  throw new ConsanguinityApiError({
    kind: 'server',
    status,
    detail,
    message: detail ?? options.serverFallback,
  });
}
function mapTransportError(
  error: unknown,
  fallbackMessage: string,
): ConsanguinityApiError {
  if (error instanceof ConsanguinityApiError) {
    return error;
  }
  if (isAbortError(error)) {
    return new ConsanguinityApiError({
      kind: 'aborted',
      message: 'Request cancelled.',
      detail: 'Request cancelled.',
    });
  }
  return new ConsanguinityApiError({
    kind: 'network',
    message: fallbackMessage,
    detail: error instanceof Error ? error.message : undefined,
  });
}
export async function fetchAnnotationStatus(
  options: { token?: string | null; signal?: AbortSignal } = {},
): Promise<AnnotationStatusResponse> {
  try {
    const response = await fetch(`${CONSANGUINITY_API_BASE}/annotation-status`, {
      method: 'GET',
      headers: { Accept: 'application/json', ...authHeaders(options.token) },
      signal: options.signal,
    });
    if (!response.ok) {
      await raiseHttpError(response, {
        serverFallback: 'Annotation status could not be loaded.',
        validationFallback: 'Annotation status request was invalid.',
      });
    }
    const data: unknown = await response.json();
    if (!isRecord(data)) {
      throw new ConsanguinityApiError({
        kind: 'server',
        message: 'Annotation status could not be loaded.',
      });
    }
    return data as unknown as AnnotationStatusResponse;
  } catch (error) {
    throw mapTransportError(error, 'Unable to reach the annotation status service.');
  }
}
export async function assessVcf(
  formData: FormData,
  options: { token?: string | null; signal?: AbortSignal } = {},
): Promise<OffspringRiskAssessmentResponse> {
  try {
    const response = await fetch(`${CONSANGUINITY_API_BASE}/assess-vcf`, {
      method: 'POST',
      headers: { Accept: 'application/json', ...authHeaders(options.token) },
      body: formData,
      signal: options.signal,
    });
    if (!response.ok) {
      await raiseHttpError(response, {
        serverFallback: 'Assessment failed due to an internal error.',
        validationFallback: 'The assessment request was invalid.',
      });
    }
    const data: unknown = await response.json();
    if (!isRecord(data)) {
      throw new ConsanguinityApiError({
        kind: 'server',
        message: 'Assessment failed due to an internal error.',
      });
    }
    return data as unknown as OffspringRiskAssessmentResponse;
  } catch (error) {
    throw mapTransportError(error, 'Unable to reach the assessment service.');
  }
}
async function postAssessmentJson(
  path: string,
  payload: OffspringRiskAssessmentResponse,
  options: {
    token?: string | null;
    signal?: AbortSignal;
    serverFallback: string;
    validationFallback: string;
    networkMessage: string;
  },
): Promise<Response> {
  try {
    const response = await fetch(`${CONSANGUINITY_API_BASE}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...authHeaders(options.token),
      },
      body: JSON.stringify(payload),
      signal: options.signal,
    });
    if (!response.ok) {
      await raiseHttpError(response, {
        serverFallback: options.serverFallback,
        validationFallback: options.validationFallback,
      });
    }
    return response;
  } catch (error) {
    throw mapTransportError(error, options.networkMessage);
  }
}
export async function fetchReportBlob(
  payload: OffspringRiskAssessmentResponse,
  options: {
    download?: boolean;
    token?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<Blob> {
  const query = options.download ? '?download=true' : '';
  const response = await postAssessmentJson(`/report${query}`, payload, {
    token: options.token,
    signal: options.signal,
    serverFallback: 'Report could not be generated.',
    validationFallback: 'The report request was invalid.',
    networkMessage: 'Unable to reach the report service. Please try again.',
  });
  try {
    const blob = await response.blob();
    if (blob.size === 0) {
      throw new ConsanguinityApiError({
        kind: 'server',
        message: 'Report could not be generated.',
      });
    }
    return blob;
  } catch (error) {
    throw mapTransportError(error, 'Report could not be generated.');
  }
}
export async function fetchExplanation(
  payload: OffspringRiskAssessmentResponse,
  options: { token?: string | null; signal?: AbortSignal } = {},
): Promise<Explanation> {
  const response = await postAssessmentJson('/explain', payload, {
    token: options.token,
    signal: options.signal,
    serverFallback: 'Summary could not be generated.',
    validationFallback: 'The summary request was invalid.',
    networkMessage: 'Unable to reach the summary service. Please try again.',
  });
  try {
    const data: unknown = await response.json();
    if (!isRecord(data) || typeof data.text !== 'string') {
      throw new ConsanguinityApiError({
        kind: 'server',
        message: 'Summary could not be generated.',
      });
    }
    return data as unknown as Explanation;
  } catch (error) {
    throw mapTransportError(error, 'Summary could not be generated.');
  }
}
