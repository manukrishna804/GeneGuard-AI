import { useEffect, useRef, useState } from 'react';
import {
  ConsanguinityApiError,
  fetchExplanation,
  fetchReportBlob,
} from '../../api/consanguinity';
import type {
  Explanation,
  OffspringRiskAssessmentResponse,
} from '../../types/consanguinity';
import {
  formatCount,
  getCalculatedFindings,
  getNeedsInfoFindings,
} from './format';
import { BulletList, Icon } from './ui';
const REPORT_FILENAME = 'geneguard_module4_report.html';
function apiErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ConsanguinityApiError) {
    return error.message || fallback;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}
function revokeLater(url: string) {
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
function SummaryCount({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <dt className="text-xs font-medium text-gray-600">{label}</dt>
      <dd className="text-lg font-semibold text-gray-900">
        {formatCount(value)}
      </dd>
    </div>
  );
}
export default function ResultsSummary({
  result,
  token,
}: {
  result: OffspringRiskAssessmentResponse;
  token?: string | null;
}) {
  const [reportBusy, setReportBusy] = useState<'open' | 'download' | null>(
    null,
  );
  const [reportError, setReportError] = useState('');
  const [explainBusy, setExplainBusy] = useState(false);
  const [explainError, setExplainError] = useState('');
  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const reportController = useRef<AbortController | null>(null);
  const explainController = useRef<AbortController | null>(null);
  useEffect(() => {
    return () => {
      reportController.current?.abort();
      explainController.current?.abort();
    };
  }, []);
  const handleOpenReport = async () => {
    if (reportBusy) return;
    reportController.current?.abort();
    const controller = new AbortController();
    reportController.current = controller;
    setReportBusy('open');
    setReportError('');
    try {
      const blob = await fetchReportBlob(result, {
        download: false,
        token,
        signal: controller.signal,
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.target = '_blank';
      anchor.rel = 'noopener noreferrer';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      revokeLater(url);
    } catch (error) {
      if (
        !(error instanceof ConsanguinityApiError && error.kind === 'aborted')
      ) {
        setReportError(
          apiErrorMessage(error, 'Report could not be generated.'),
        );
      }
    } finally {
      if (reportController.current === controller) {
        reportController.current = null;
      }
      setReportBusy(null);
    }
  };
  const handleDownloadReport = async () => {
    if (reportBusy) return;
    reportController.current?.abort();
    const controller = new AbortController();
    reportController.current = controller;
    setReportBusy('download');
    setReportError('');
    try {
      const blob = await fetchReportBlob(result, {
        download: true,
        token,
        signal: controller.signal,
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = REPORT_FILENAME;
      anchor.rel = 'noopener';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      revokeLater(url);
    } catch (error) {
      if (
        !(error instanceof ConsanguinityApiError && error.kind === 'aborted')
      ) {
        setReportError(
          apiErrorMessage(error, 'Report could not be downloaded.'),
        );
      }
    } finally {
      if (reportController.current === controller) {
        reportController.current = null;
      }
      setReportBusy(null);
    }
  };
  const handleExplain = async () => {
    if (explainBusy) return;
    explainController.current?.abort();
    const controller = new AbortController();
    explainController.current = controller;
    setExplainBusy(true);
    setExplainError('');
    try {
      const response = await fetchExplanation(result, {
        token,
        signal: controller.signal,
      });
      setExplanation(response);
    } catch (error) {
      if (
        !(error instanceof ConsanguinityApiError && error.kind === 'aborted')
      ) {
        setExplainError(
          apiErrorMessage(error, 'Summary could not be generated.'),
        );
      }
    } finally {
      if (explainController.current === controller) {
        explainController.current = null;
      }
      setExplainBusy(false);
    }
  };
  const calculatedCount = getCalculatedFindings(result).length;
  const needsInfoCount = getNeedsInfoFindings(result).length;
  const uncertainCount =
    result.uncertain_variant_count ?? 0;
  const buttonClass =
    'inline-flex items-center gap-1.5 rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-sm font-medium text-gray-900 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60';
  const primaryButtonClass =
    'inline-flex items-center gap-1.5 rounded-lg bg-gray-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-gray-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60';
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-gray-200 bg-white px-4 py-3">
        <dl className="flex flex-wrap gap-x-6 gap-y-2">
          <SummaryCount label="Calculated findings" value={calculatedCount} />
          <SummaryCount label="Needs more information" value={needsInfoCount} />
          <SummaryCount
            label="Uncertain variants excluded"
            value={uncertainCount}
          />
        </dl>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleOpenReport}
            disabled={reportBusy !== null}
            className={primaryButtonClass}
          >
            <Icon
              name={reportBusy === 'open' ? 'autorenew' : 'open_in_new'}
              className={reportBusy === 'open' ? 'animate-spin text-base' : 'text-base'}
            />
            {reportBusy === 'open' ? 'Preparing report…' : 'Open report'}
          </button>
          <button
            type="button"
            onClick={handleDownloadReport}
            disabled={reportBusy !== null}
            className={buttonClass}
          >
            <Icon
              name={reportBusy === 'download' ? 'autorenew' : 'download'}
              className={
                reportBusy === 'download'
                  ? 'animate-spin text-base'
                  : 'text-base'
              }
            />
            {reportBusy === 'download'
              ? 'Preparing download…'
              : 'Download report'}
          </button>
          <button
            type="button"
            onClick={handleExplain}
            disabled={explainBusy}
            className={buttonClass}
          >
            <Icon
              name={explainBusy ? 'autorenew' : 'auto_awesome'}
              className={explainBusy ? 'animate-spin text-base' : 'text-base'}
            />
            {explainBusy ? 'Generating summary…' : 'Plain-language summary'}
          </button>
        </div>
      </div>
      <p
        role="note"
        className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-950"
      >
        Research decision-support tool. Not a diagnosis; results should be
        reviewed by a clinical geneticist.
      </p>
      {reportError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
        >
          <Icon name="error" className="text-base" />
          <span>{reportError}</span>
        </div>
      )}
      {explainError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
        >
          <Icon name="error" className="text-base" />
          <span>{explainError}</span>
        </div>
      )}
      {explanation && (
        <div className="rounded-lg border border-violet-200 bg-violet-50 p-4 text-sm text-violet-950">
          <p className="font-semibold">
            {explanation.method === 'llm'
              ? 'AI-generated summary (verify against the detailed results)'
              : 'Plain-language summary'}
          </p>
          <p className="mt-1 whitespace-pre-wrap break-words">
            {explanation.text}
          </p>
          {explanation.problems && explanation.problems.length > 0 && (
            <div className="mt-2">
              <p className="text-xs font-semibold">Validation notes</p>
              <BulletList items={explanation.problems} className="mt-1" />
            </div>
          )}
          {explanation.provider_error && (
            <p role="status" className="mt-2 text-xs">
              Provider notice: {explanation.provider_error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
