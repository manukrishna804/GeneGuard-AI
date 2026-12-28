import type { PRSResponse, PRSResult } from './prsTypes';
import {
  buildCoverageText,
  formatScore,
  getExclusionItems,
  isFiniteNumber,
  statusLabel,
} from './prsFormatting';

function statusBadgeClass(status?: string | null): string {
  switch (status) {
    case 'CALCULATED':
      return 'bg-green-50 text-green-700 border-green-200';
    case 'PARTIAL_COVERAGE':
    case 'INSUFFICIENT_COVERAGE':
    case 'BUILD_MISMATCH':
      return 'bg-amber-50 text-amber-700 border-amber-200';
    case 'ERROR':
      return 'bg-red-50 text-red-700 border-red-200';
    default:
      return 'bg-gray-100 text-gray-600 border-gray-200';
  }
}

function SaveStatus({ result }: { result: PRSResult }) {
  if (result.saved === true) {
    return (
      <div className="flex items-center gap-2 text-xs text-green-700 bg-green-50 border border-green-100 rounded px-3 py-2">
        <span className="material-symbols-outlined text-sm">check_circle</span>
        Saved to patient record.
      </div>
    );
  }

  if (result.saved === false) {
    return (
      <div className="text-xs bg-amber-50 border border-amber-200 rounded px-3 py-2 text-amber-800">
        <p className="font-semibold">
          Not saved{result.save_skipped_reason ? `: ${result.save_skipped_reason}` : '.'}
        </p>
        {result.message && (
          <p className="mt-1 text-amber-700">{result.message}</p>
        )}
      </div>
    );
  }

  return (
    <p className="text-xs text-gray-400">Save status is not available.</p>
  );
}

function Score100Block({ result }: { result: PRSResult }) {
  if (isFiniteNumber(result.score_100)) {
    return (
      <div className="bg-gray-50 border border-gray-100 rounded-lg p-3">
        <p className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1">
          Score 100
        </p>
        <p className="text-lg font-bold text-gray-900">{result.score_100}</p>
        {result.score_100_status && (
          <p className="text-xs text-gray-500 mt-1">
            Status: {result.score_100_status}
          </p>
        )}
        {result.score_100_reference && (
          <p className="text-xs text-gray-500">
            Reference: {result.score_100_reference}
          </p>
        )}
        {result.score_100_message && (
          <p className="text-xs text-gray-500 mt-1">{result.score_100_message}</p>
        )}
      </div>
    );
  }

  return (
    <div className="bg-gray-50 border border-gray-100 rounded-lg p-3">
      <p className="text-xs text-gray-700">No validated percentile is available yet.</p>
      {result.score_100_message && (
        <p className="text-xs text-gray-500 mt-1">{result.score_100_message}</p>
      )}
    </div>
  );
}

function RawPrsBlock({ result }: { result: PRSResult }) {
  if (!isFiniteNumber(result.prs)) {
    return (
      <p className="text-xs text-gray-500">Raw PRS is not available for this result.</p>
    );
  }

  return (
    <div className="bg-gray-50 border border-gray-100 rounded-lg p-3">
      <p className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1">
        Raw PRS
      </p>
      <p className="text-lg font-bold text-gray-900">{formatScore(result.prs)}</p>
      <p className="text-xs text-gray-500 mt-1">
        Raw score. It only has meaning when compared with a reference population.
      </p>
    </div>
  );
}

function ResultCard({ result }: { result: PRSResult }) {
  const status = result.status ?? null;
  const isError = status === 'ERROR';
  const isBuildMismatch = status === 'BUILD_MISMATCH';
  const isPartial = status === 'PARTIAL_COVERAGE';
  const coverageText = buildCoverageText(result.qc);
  const exclusionItems = getExclusionItems(result);

  return (
    <article className="bg-white border border-gray-200 rounded-xl shadow-sm p-5 flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-bold text-gray-900 text-lg">
            {result.disease || 'Unknown disease'}
          </h3>
          <p className="text-xs text-gray-500">
            {result.model_name || result.pgs_id || 'Model not specified'}
          </p>
        </div>
        <span
          className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold border ${statusBadgeClass(status)}`}
        >
          {statusLabel(status)}
        </span>
      </div>

      {isError ? (
        <>
          <div className="bg-red-50 border border-red-200 rounded-lg p-3 text-xs text-red-700 flex items-start gap-2">
            <span className="material-symbols-outlined text-red-500 text-sm mt-0.5">error</span>
            <p>{result.error || 'PRS calculation failed.'}</p>
          </div>
          <SaveStatus result={result} />
        </>
      ) : (
        <>
          <div className="text-xs text-gray-600 flex flex-wrap gap-x-4 gap-y-1">
            <span>
              Build status:{' '}
              <span className="font-medium text-gray-800">
                {result.build_status || 'Not available'}
              </span>
            </span>
            {isBuildMismatch && (
              <>
                <span>
                  VCF build:{' '}
                  <span className="font-medium text-gray-800">
                    {result.vcf_genome_build || 'Not available'}
                  </span>
                </span>
                <span>
                  Model build:{' '}
                  <span className="font-medium text-gray-800">
                    {result.pgs_genome_build || 'Not available'}
                  </span>
                </span>
              </>
            )}
          </div>

          {result.warning && (
            <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-800">
              <span className="font-semibold">Build warning: </span>
              {result.warning}
            </div>
          )}

          {isBuildMismatch ? (
            <p className="text-xs text-gray-600">
              PRS was not calculated because the VCF and model genome builds do not match.
            </p>
          ) : (
            <>
              <RawPrsBlock result={result} />
              <Score100Block result={result} />

              {coverageText ? (
                <div className="bg-gray-50 border border-gray-100 rounded-lg p-3">
                  <p className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1">
                    Coverage
                  </p>
                  <p className="text-xs text-gray-700">{coverageText}</p>
                </div>
              ) : (
                <p className="text-xs text-gray-500">
                  Coverage information is not available.
                </p>
              )}

              {isPartial && (
                <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-800">
                  Exomes capture only part of most PRS models, so partial coverage is expected for this result.
                </div>
              )}
            </>
          )}

          {isBuildMismatch && <Score100Block result={result} />}

          <details className="bg-gray-50 border border-gray-100 rounded-lg p-3">
            <summary className="text-xs font-semibold text-gray-600 cursor-pointer select-none">
              Details
            </summary>
            <dl className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1 text-xs">
              {exclusionItems.map(item => (
                <div key={item.label} className="flex justify-between gap-3 border-b border-gray-100 py-1">
                  <dt className="text-gray-500">{item.label}</dt>
                  <dd className="font-mono text-gray-800 text-right">{item.value}</dd>
                </div>
              ))}
            </dl>
          </details>

          <SaveStatus result={result} />
        </>
      )}
    </article>
  );
}

interface PRSResultsSectionProps {
  result: PRSResponse | null;
}

export default function PRSResultsSection({ result }: PRSResultsSectionProps) {
  if (!result) return null;

  const results = Array.isArray(result.results) ? result.results : [];

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-gray-500 uppercase tracking-wider flex items-center gap-2">
            <span className="material-symbols-outlined text-base text-primary">genetics</span>
            Polygenic Risk Score Results ({results.length})
          </h2>
          <p className="text-xs text-gray-500 mt-1">
            Patient ID: <span className="font-mono">{result.patient_id || 'Not available'}</span>
            {result.vcf_sample_id && (
              <>
                {' '}· VCF sample ID: <span className="font-mono">{result.vcf_sample_id}</span>
              </>
            )}
          </p>
        </div>
      </div>

      {results.length === 0 ? (
        <div className="bg-white border border-gray-200 rounded-xl p-6 shadow-sm text-sm text-gray-500">
          No PRS results were returned.
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          {results.map((item, index) => (
            <ResultCard key={`${item.disease}-${index}`} result={item} />
          ))}
        </div>
      )}
    </section>
  );
}
