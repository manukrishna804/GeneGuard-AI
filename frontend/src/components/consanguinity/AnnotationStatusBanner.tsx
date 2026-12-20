import type { AnnotationStatusResponse } from '../../types/consanguinity';
import { formatCount, formatTimestamp } from './format';
import { Icon, StatusChip } from './ui';

function SourceDetails({ status }: { status: AnnotationStatusResponse }) {
  if (status.source === 'none') {
    return (
      <div
        role="alert"
        className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
      >
        <div className="flex items-start gap-3">
          <Icon name="warning" className="text-amber-700" />
          <div className="space-y-1">
            <p className="font-semibold">
              No annotation source is configured on the server: variants will
              not be classified and no risks can be calculated.
            </p>
            <p className="text-sm text-amber-900">
              Uploads are still accepted for parsing and diagnostics, but
              classification-dependent results will not be produced until an
              annotation source is configured.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (status.source === 'live_clinvar') {
    return (
      <div
        role="alert"
        className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
      >
        <div className="flex items-start gap-3">
          <Icon name="warning" className="text-amber-700" />
          <div className="space-y-1">
            <p className="font-semibold">
              Live ClinVar matching is enabled, but matches are unverified.
            </p>
            <p className="text-sm text-amber-900">
              Classifications are retrieved live and are not independently
              verified by this application. ClinVar classifications can change
              over time and must be reviewed with a clinical geneticist.
            </p>
          </div>
        </div>
      </div>
    );
  }

  const rowEntries = Object.entries(status.row_counts ?? {});

  return (
    <div className="rounded-xl border border-sky-200 bg-sky-50 p-4 text-sky-950">
      <div className="flex items-start gap-3">
        <Icon name="database" className="text-sky-700" />
        <div className="min-w-0 flex-1 space-y-2">
          <p className="font-semibold">Offline annotation index configured</p>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
            <div className="flex flex-wrap gap-1">
              <dt className="font-medium">Index file:</dt>
              <dd className="break-all">
                {status.index_file_name ?? 'not reported'}
              </dd>
            </div>
            <div className="flex flex-wrap gap-1">
              <dt className="font-medium">Indexed date:</dt>
              <dd>{formatTimestamp(status.indexed_at)}</dd>
            </div>
          </dl>
          {rowEntries.length > 0 && (
            <div>
              <p className="text-sm font-medium">Index row counts:</p>
              <ul className="mt-1 grid grid-cols-1 gap-x-6 gap-y-0.5 text-sm sm:grid-cols-2">
                {rowEntries.map(([key, value]) => (
                  <li key={key} className="flex flex-wrap gap-1">
                    <span className="text-sky-800">
                      {key.replaceAll('_', ' ')}:
                    </span>
                    <span className="font-semibold">{formatCount(value)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {(status.source_file_names ?? []).length > 0 && (
            <p className="text-xs text-sky-900">
              Source files: {(status.source_file_names ?? []).join(', ')}
            </p>
          )}
          {status.error && (
            <p
              role="alert"
              className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950"
            >
              Index notice: {status.error}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

export default function AnnotationStatusBanner({
  status,
  loading,
  error,
}: {
  status: AnnotationStatusResponse | null;
  loading: boolean;
  error: string;
}) {
  if (loading) {
    return (
      <div
        role="status"
        className="flex items-center gap-2 rounded-xl border border-gray-200 bg-white p-4 text-sm text-gray-600"
      >
        <Icon name="hourglass_top" className="animate-pulse text-gray-500" />
        Checking annotation source configuration…
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="status"
        className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950"
      >
        <div className="flex items-start gap-3">
          <Icon name="cloud_off" className="text-amber-700" />
          <div>
            <p className="font-semibold">
              Annotation status is unavailable.
            </p>
            <p className="mt-0.5">
              {error} You can still try an assessment; server-side validation
              and default limits remain active.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (!status) {
    return null;
  }

  const carrier = status.carrier_frequencies;
  const carrierConfigured = Boolean(carrier?.configured);

  return (
    <section aria-label="Annotation source status" className="space-y-3">
      <SourceDetails status={status} />
      <div className="flex flex-wrap items-center gap-2">
        <StatusChip
          className={
            carrierConfigured
              ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
              : 'border-slate-300 bg-slate-100 text-slate-800'
          }
        >
          <Icon
            name={
              carrierConfigured ? 'check_circle' : 'radio_button_unchecked'
            }
            className="text-sm"
          />
          Carrier frequencies:{' '}
          {carrierConfigured
            ? `configured${carrier?.file_name ? ` (${carrier.file_name})` : ''}`
            : 'not configured'}
        </StatusChip>
        {carrierConfigured && carrier && (
          <StatusChip className="border-slate-300 bg-white text-slate-700">
            {formatCount(carrier.population_count)} populations ·{' '}
            {formatCount(carrier.row_count)} rows
          </StatusChip>
        )}
        <StatusChip
          className={
            status.llm_enabled
              ? 'border-violet-300 bg-violet-50 text-violet-900'
              : 'border-slate-300 bg-slate-100 text-slate-800'
          }
        >
          <Icon
            name={status.llm_enabled ? 'auto_awesome' : 'smart_toy'}
            className="text-sm"
          />
          AI plain-language summary: {status.llm_enabled ? 'enabled' : 'disabled'}
        </StatusChip>
        <StatusChip className="border-slate-300 bg-white text-slate-700">
          Default assembly: {status.default_assembly || 'not reported'}
        </StatusChip>
        <StatusChip className="border-slate-300 bg-white text-slate-700">
          Max upload: {status.max_vcf_mb} MB per VCF
        </StatusChip>
      </div>
      {carrier?.error && (
        <p
          className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-950"
          role="status"
        >
          Carrier-frequency notice: {carrier.error}
        </p>
      )}
    </section>
  );
}
