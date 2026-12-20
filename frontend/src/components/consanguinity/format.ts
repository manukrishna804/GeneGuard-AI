/**
 * Format a backend probability for display. This mirrors the backend's
 * report formatting and never recomputes a probability.
 */
export function formatProbability(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return 'not calculated';
  }
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) {
    return 'not calculated';
  }
  if (numeric === 0) {
    return '0%';
  }
  const percentage = numeric * 100;
  if (numeric > 0 && percentage < 0.01) {
    return '<0.01%';
  }
  let formatted = percentage.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
  if (!formatted || formatted === '-0') {
    formatted = '0';
  }
  return `${formatted}%`;
}

export function formatNumberOrNotCalculated(
  value: number | null | undefined,
): string {
  if (value === null || value === undefined) {
    return 'not calculated';
  }
  if (!Number.isFinite(value)) {
    return 'not calculated';
  }
  return String(value);
}

export function formatBp(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return 'not reported';
  }
  return `${value.toLocaleString('en-US')} bp`;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return '0';
  }
  return String(value);
}

export function formatTimestamp(value: string | null | undefined): string {
  if (!value) {
    return 'not reported';
  }
  return value;
}

export function formatLabel(value: string | null | undefined): string {
  if (!value) {
    return 'not reported';
  }
  return value.replaceAll('_', ' ');
}

export function humanizeText(value: string | null | undefined): string {
  if (!value) {
    return 'not reported';
  }
  return value;
}

export function formatRecordEntries(
  record: Record<string, unknown> | null | undefined,
): Array<[string, string]> {
  if (!record) {
    return [];
  }
  return Object.entries(record).map(([key, value]) => {
    if (value === null || value === undefined) {
      return [key, 'not reported'];
    }
    if (typeof value === 'object') {
      try {
        return [key, JSON.stringify(value)];
      } catch {
        return [key, String(value)];
      }
    }
    return [key, String(value)];
  });
}
