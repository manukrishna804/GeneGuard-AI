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

export default function ReportActions({
  result,
  token,
  llmEnabled,
}: {
  result: OffspringRiskAssessmentResponse;
  token?: string | null;
  llmEnabled: boolean;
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
      if (!(error instanceof ConsanguinityApiError && error.kind === 'aborted')) {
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
      if (!(error instanceof ConsanguinityApiError && error.kind === 'aborted')) {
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
      if (!(error instanceof ConsanguinityApiError && error.kind === 'aborted')) {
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

  const summaryLabel =
    explanation?.method === 'llm'
      ? 'AI-generated summary (verify against the detailed results)'
      : 'Automatically generated summary';

  return (
    <section
      aria-label="Report and summary actions"
      className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm"
    >
      <h3 className="mb-1 flex items-center gap-2 text-lg font-semibold text-gray-900">
        <Icon name="description" className="text-primary" />
        Reports and summaries
      </h3>
      <p className="mb-5 text-sm text-gray-600">
        The HTML report is rendered by the server from this response. It is
        separate from the results below and does not replace them.
      </p>

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={handleOpenReport}
          disabled={reportBusy !== null}
          className="inline-flex items-center gap-2 rounded-lg bg-gray-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-gray-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Icon
            name={reportBusy === 'open' ? 'autorenew' : 'open_in_new'}
            className={reportBusy === 'open' ? 'animate-spin' : ''}
          />
          {reportBusy === 'open' ? 'Preparing report…' : 'Open report in new tab'}
        </button>
        <button
          type="button"
          onClick={handleDownloadReport}
          disabled={reportBusy !== null}
          className="inline-flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm font-medium text-gray-900 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Icon
            name={reportBusy === 'download' ? 'autorenew' : 'download'}
            className={reportBusy === 'download' ? 'animate-spin' : ''}
          />
          {reportBusy === 'download'
            ? 'Preparing download…'
            : 'Download HTML report'}
        </button>
        {llmEnabled && (
          <button
            type="button"
            onClick={handleExplain}
            disabled={explainBusy}
            className="inline-flex items-center gap-2 rounded-lg border border-violet-300 bg-violet-50 px-4 py-2.5 text-sm font-medium text-violet-900 hover:bg-violet-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-700 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Icon
              name={explainBusy ? 'autorenew' : 'auto_awesome'}
              className={explainBusy ? 'animate-spin' : ''}
            />
            {explainBusy
              ? 'Generating summary…'
              : 'Generate plain-language summary'}
          </button>
        )}
      </div>

      {!llmEnabled && (
        <p className="mt-3 text-xs text-gray-600">
          Plain-language AI summarization is disabled by the server
          configuration, so the summary control is hidden.
        </p>
      )}

      {reportError && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
        >
          <Icon name="error" className="text-base" />
          <span>{reportError}</span>
        </div>
      )}
      {explainError && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
        >
          <Icon name="error" className="text-base" />
          <span>{explainError}</span>
        </div>
      )}

      {explanation && (
        <div className="mt-5 rounded-lg border border-violet-200 bg-violet-50 p-4">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h4 className="text-sm font-semibold text-violet-950">
              {summaryLabel}
            </h4>
            <span className="rounded-full border border-violet-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-violet-900">
              {explanation.method === 'llm' ? 'LLM output' : 'Template output'}
            </span>
            {!explanation.validated && (
              <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                Validation problems reported
              </span>
            )}
          </div>
          <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-gray-900">
            {explanation.text}
          </p>
          {explanation.problems && explanation.problems.length > 0 && (
            <div className="mt-3">
              <p className="text-xs font-semibold text-amber-950">
                Validation problems:
              </p>
              <BulletList
                items={explanation.problems}
                className="mt-1 text-amber-950"
              />
            </div>
          )}
          {explanation.provider_error && (
            <p
              role="status"
              className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950"
            >
              Provider notice: {explanation.provider_error}
            </p>
          )}
          <p className="mt-3 text-xs text-violet-900">
            This summary is an aid only. Verify all statements against the
            detailed results and review them with a clinical geneticist.
          </p>
        </div>
      )}
    </section>
  );
}
