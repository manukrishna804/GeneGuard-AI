import { useId, useState } from 'react';
import type { ReactNode } from 'react';

export function Icon({
  name,
  className = '',
}: {
  name: string;
  className?: string;
}) {
  return (
    <span
      className={`material-symbols-outlined shrink-0 ${className}`}
      aria-hidden="true"
    >
      {name}
    </span>
  );
}

export function StatusChip({
  children,
  className = 'bg-slate-100 text-slate-800 border-slate-300',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${className}`}
    >
      {children}
    </span>
  );
}

export function Collapsible({
  title,
  children,
  defaultOpen = false,
  summary,
}: {
  title: string;
  children: ReactNode;
  defaultOpen?: boolean;
  summary?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();

  return (
    <div className="rounded-lg border border-gray-200 bg-white">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls={panelId}
        className="flex w-full items-center justify-between gap-3 rounded-lg px-4 py-3 text-left text-sm font-semibold text-gray-900 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        <span className="flex items-center gap-2">
          <Icon
            name={open ? 'expand_more' : 'chevron_right'}
            className="text-lg text-gray-500"
          />
          <span>
            {title}
            {summary && (
              <span className="ml-2 text-xs font-normal text-gray-500">
                {summary}
              </span>
            )}
          </span>
        </span>
      </button>
      {open && (
        <div
          id={panelId}
          className="border-t border-gray-100 px-4 py-4 text-sm text-gray-700"
        >
          {children}
        </div>
      )}
    </div>
  );
}

export function BulletList({
  items,
  emptyText = 'None reported.',
  className = '',
}: {
  items: Array<string | null | undefined> | null | undefined;
  emptyText?: string;
  className?: string;
}) {
  const visible = (items ?? []).filter(
    (item): item is string => typeof item === 'string' && item.trim() !== '',
  );
  if (visible.length === 0) {
    return <p className="text-sm text-gray-500">{emptyText}</p>;
  }
  return (
    <ul className={`list-disc space-y-1 pl-5 text-sm ${className}`}>
      {visible.map((item, index) => (
        <li key={`${index}-${item}`} className="break-words">
          {item}
        </li>
      ))}
    </ul>
  );
}
