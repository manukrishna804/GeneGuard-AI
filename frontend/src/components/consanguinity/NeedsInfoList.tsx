import { useId, useState } from 'react';
import type { ParentId, RiskFinding } from '../../types/consanguinity';
import {
  PARENT_LABELS,
  getConfirmableNegative,
  needsInfoHelp,
} from './format';
import { Icon } from './ui';

export interface ConfirmedGeneTarget {
  parent: ParentId;
  gene: string;
}

function dedupeTargets(targets: ConfirmedGeneTarget[]): ConfirmedGeneTarget[] {
  const seen = new Set<string>();
  return targets.filter((target) => {
    const key = `${target.parent}\u0000${target.gene.toUpperCase()}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function NeedsInfoRow({
  finding,
  pending,
  disabled,
  onConfirmNegative,
}: {
  finding: RiskFinding;
  pending: boolean;
  disabled: boolean;
  onConfirmNegative?: (findingId: string, parent: ParentId, gene: string) => void;
}) {
  const checkboxId = useId();
  const [open, setOpen] = useState(false);
  const [checked, setChecked] = useState(false);
  const confirmable = getConfirmableNegative(finding);
  return (
    <li className="px-4 py-3 text-sm" aria-busy={pending || undefined}>
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="font-semibold text-gray-900">
          {finding.gene || 'Gene not assigned'}
        </span>
        {finding.condition && (
          <span className="text-xs text-gray-600">{finding.condition}</span>
        )}
      </div>
      <p className="mt-1 break-words text-gray-800">
        {finding.reason || 'No reason was reported.'}
      </p>
      <p className="mt-1 break-words text-xs text-gray-700">
        <span className="font-semibold">What would help:</span>{' '}
        {needsInfoHelp(finding.reason_code)}
      </p>
      {confirmable && pending && (
        <p role="status" className="mt-2 inline-flex items-center gap-1.5 text-xs font-medium text-primary">
          <Icon name="autorenew" className="animate-spin text-base" />
          Updating with confirmed negative test…
        </p>
      )}
      {confirmable && !pending && (
        <div className="mt-2">
          {!open ? (
            <button
              type="button"
              onClick={() => setOpen(true)}
              disabled={disabled}
              className="inline-flex items-center gap-1 rounded-lg border border-primary/40 bg-white px-2.5 py-1.5 text-xs font-medium text-primary hover:bg-primary/5 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
            >
              Other parent tested negative…
            </button>
          ) : (
            <div className="rounded-lg border border-gray-300 bg-gray-50 p-3">
              <label htmlFor={checkboxId} className="flex items-start gap-2 text-xs font-medium text-gray-900">
                <input
                  id={checkboxId}
                  type="checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={(event) => setChecked(event.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
                />
                <span>
                  A negative test result for {confirmable.gene} is available for{' '}
                  {PARENT_LABELS[confirmable.parent]}
                </span>
              </label>
              <div className="mt-2 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={!checked || disabled}
                  onClick={() =>
                    onConfirmNegative?.(
                      confirmable.findingId,
                      confirmable.parent,
                      confirmable.gene,
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg bg-primary px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-primary/90 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  Confirm and update
                </button>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => {
                    setOpen(false);
                    setChecked(false);
                  }}
                  className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-60"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

export default function NeedsInfoList({
  findings,
  pendingFindingId = null,
  pendingAll = false,
  disabled = false,
  onConfirmNegative,
  onConfirmAll,
}: {
  findings: RiskFinding[];
  pendingFindingId?: string | null;
  pendingAll?: boolean;
  disabled?: boolean;
  onConfirmNegative?: (findingId: string, parent: ParentId, gene: string) => void;
  onConfirmAll?: (targets: ConfirmedGeneTarget[]) => void;
}) {
  const bulkCheckboxId = useId();
  const [showAll, setShowAll] = useState(false);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkChecked, setBulkChecked] = useState(false);
  if (findings.length === 0) {
    return null;
  }
  const actionable = dedupeTargets(
    findings.flatMap((finding) => {
      const confirmable = getConfirmableNegative(finding);
      return confirmable
        ? [{ parent: confirmable.parent, gene: confirmable.gene }]
        : [];
    }),
  );
  const visible = showAll ? findings : findings.slice(0, 8);
  const hiddenCount = Math.max(0, findings.length - 8);
  return (
    <section aria-labelledby="needs-info-heading">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 id="needs-info-heading" className="text-lg font-semibold text-gray-900">
          Needs more information
        </h3>
        {actionable.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {pendingAll && (
              <span role="status" className="inline-flex items-center gap-1.5 text-xs font-medium text-primary">
                <Icon name="autorenew" className="animate-spin text-base" />
                Updating…
              </span>
            )}
            <button
              type="button"
              disabled={disabled || pendingAll}
              onClick={() => setBulkOpen((value) => !value)}
              className="text-sm font-medium text-primary underline underline-offset-2 hover:text-primary/80 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
            >
              Confirm all listed
            </button>
          </div>
        )}
      </div>
      {bulkOpen && actionable.length > 0 && (
        <div className="mb-2 rounded-lg border border-gray-300 bg-gray-50 p-3 text-xs">
          <p className="text-gray-800">
            This records reported negative test results for:{' '}
            {actionable
              .map((target) => `${target.gene} (${PARENT_LABELS[target.parent]})`)
              .join(', ')}
            .
          </p>
          <label htmlFor={bulkCheckboxId} className="mt-2 flex items-start gap-2 font-medium text-gray-900">
            <input
              id={bulkCheckboxId}
              type="checkbox"
              checked={bulkChecked}
              disabled={disabled || pendingAll}
              onChange={(event) => setBulkChecked(event.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
            />
            <span>I confirm negative test results exist for all listed genes</span>
          </label>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={!bulkChecked || disabled || pendingAll}
              onClick={() => onConfirmAll?.(actionable)}
              className="inline-flex items-center gap-1 rounded-lg bg-primary px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-primary/90 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              Confirm and update
            </button>
            <button
              type="button"
              disabled={disabled || pendingAll}
              onClick={() => {
                setBulkOpen(false);
                setBulkChecked(false);
              }}
              className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-60"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
      <ul className="divide-y divide-gray-200 rounded-lg border border-gray-200 bg-white">
        {visible.map((finding, index) => (
          <NeedsInfoRow
            key={`${finding.finding_id}-${index}`}
            finding={finding}
            pending={pendingFindingId === finding.finding_id || pendingAll}
            disabled={disabled || pendingAll}
            onConfirmNegative={onConfirmNegative}
          />
        ))}
      </ul>
      {findings.length > 8 && (
        <div className="mt-2">
          <button
            type="button"
            onClick={() => setShowAll((value) => !value)}
            className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-800 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            {showAll ? 'Show fewer' : `Show ${hiddenCount} more`}
          </button>
        </div>
      )}
    </section>
  );
}
