import type {
  FamilyContextItem,
  FindingVariant,
} from '../../types/consanguinity';
import {
  FINDING_VARIANT_CLASSIFICATION_LABELS,
  ZYGOSITY_LABELS,
} from './constants';
import { formatLabel, formatNumberOrNotCalculated } from './format';
import { BulletList } from './ui';

function classificationText(variant: FindingVariant): string {
  const value = variant.classification ?? 'unknown';
  return (
    FINDING_VARIANT_CLASSIFICATION_LABELS[value] ??
    formatLabel(value)
  );
}

function zygosityText(variant: FindingVariant): string {
  const value = variant.zygosity ?? 'unknown';
  return ZYGOSITY_LABELS[value] ?? formatLabel(value);
}

export function VariantList({
  title,
  variants,
}: {
  title: string;
  variants: FindingVariant[] | undefined;
}) {
  const items = variants ?? [];
  if (items.length === 0) {
    return (
      <div>
        <h5 className="mb-1 text-sm font-semibold text-gray-900">{title}</h5>
        <p className="text-sm text-gray-500">No variants listed.</p>
      </div>
    );
  }
  return (
    <div>
      <h5 className="mb-2 text-sm font-semibold text-gray-900">{title}</h5>
      <ul className="space-y-2">
        {items.map((variant, index) => {
          const evidence = (variant.evidence_sources ?? []).filter(Boolean);
          return (
            <li
              key={variant.variant_id ?? `${title}-${index}`}
              className="rounded-lg border border-gray-200 bg-white p-3 text-sm"
            >
              <p className="font-semibold break-words text-gray-900">
                {variant.variant_name ||
                  variant.variant_id ||
                  'Variant name not reported'}
              </p>
              <dl className="mt-1 grid grid-cols-1 gap-x-4 gap-y-0.5 text-xs sm:grid-cols-2">
                {variant.variant_id && (
                  <div className="flex gap-1">
                    <dt className="font-medium text-gray-600">Variant ID:</dt>
                    <dd className="break-all">{variant.variant_id}</dd>
                  </div>
                )}
                <div className="flex gap-1">
                  <dt className="font-medium text-gray-600">Gene:</dt>
                  <dd>{variant.gene || 'not reported'}</dd>
                </div>
                <div className="flex gap-1">
                  <dt className="font-medium text-gray-600">
                    Classification:
                  </dt>
                  <dd>{classificationText(variant)}</dd>
                </div>
                <div className="flex gap-1">
                  <dt className="font-medium text-gray-600">Zygosity:</dt>
                  <dd>{zygosityText(variant)}</dd>
                </div>
                {variant.genotype && (
                  <div className="flex gap-1">
                    <dt className="font-medium text-gray-600">Genotype:</dt>
                    <dd>{variant.genotype}</dd>
                  </div>
                )}
                {variant.condition && (
                  <div className="flex gap-1">
                    <dt className="font-medium text-gray-600">Condition:</dt>
                    <dd>{variant.condition}</dd>
                  </div>
                )}
                {variant.inheritance && (
                  <div className="flex gap-1">
                    <dt className="font-medium text-gray-600">Inheritance:</dt>
                    <dd>{variant.inheritance}</dd>
                  </div>
                )}
                {variant.quality !== null && variant.quality !== undefined && (
                  <div className="flex gap-1">
                    <dt className="font-medium text-gray-600">Quality:</dt>
                    <dd>{formatNumberOrNotCalculated(variant.quality)}</dd>
                  </div>
                )}
                {variant.filter_status && (
                  <div className="flex gap-1">
                    <dt className="font-medium text-gray-600">Filter:</dt>
                    <dd>{variant.filter_status}</dd>
                  </div>
                )}
                {variant.read_depth !== null &&
                  variant.read_depth !== undefined && (
                    <div className="flex gap-1">
                      <dt className="font-medium text-gray-600">
                        Read depth:
                      </dt>
                      <dd>{variant.read_depth}</dd>
                    </div>
                  )}
                {variant.original_representation && (
                  <div className="flex gap-1 sm:col-span-2">
                    <dt className="font-medium text-gray-600">
                      Original representation:
                    </dt>
                    <dd className="break-all">
                      {variant.original_representation}
                    </dd>
                  </div>
                )}
              </dl>
              <div className="mt-2">
                <p className="text-xs font-medium text-gray-600">
                  Evidence sources:
                </p>
                {evidence.length > 0 ? (
                  <ul className="mt-1 flex flex-wrap gap-1">
                    {evidence.map((source, sourceIndex) => (
                      <li
                        key={`${source}-${sourceIndex}`}
                        className="rounded border border-gray-200 bg-gray-50 px-1.5 py-0.5 text-[11px] text-gray-700"
                      >
                        {source}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-gray-500">None reported.</p>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function FamilyContextList({
  items,
  emptyText = 'No linked family-history context.',
}: {
  items: FamilyContextItem[] | undefined;
  emptyText?: string;
}) {
  const list = items ?? [];
  if (list.length === 0) {
    return <p className="text-sm text-gray-500">{emptyText}</p>;
  }
  return (
    <ul className="space-y-2">
      {list.map((item, index) => (
        <li
          key={`${item.source}-${index}`}
          className="rounded-lg border border-gray-200 bg-white p-3 text-sm"
        >
          <p className="break-words text-gray-900">{item.description}</p>
          <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-gray-600">
            <div className="flex gap-1">
              <dt className="font-medium">Source:</dt>
              <dd>{formatLabel(item.source)}</dd>
            </div>
            {item.gene && (
              <div className="flex gap-1">
                <dt className="font-medium">Gene:</dt>
                <dd>{item.gene}</dd>
              </div>
            )}
            {item.condition && (
              <div className="flex gap-1">
                <dt className="font-medium">Condition:</dt>
                <dd>{item.condition}</dd>
              </div>
            )}
            {item.relationship && (
              <div className="flex gap-1">
                <dt className="font-medium">Relationship:</dt>
                <dd>{item.relationship}</dd>
              </div>
            )}
            {item.of_parent && item.of_parent !== 'unspecified' && (
              <div className="flex gap-1">
                <dt className="font-medium">Of parent:</dt>
                <dd>{formatLabel(item.of_parent)}</dd>
              </div>
            )}
            {item.genetically_confirmed !== null &&
              item.genetically_confirmed !== undefined && (
                <div className="flex gap-1">
                  <dt className="font-medium">Genetically confirmed:</dt>
                  <dd>{item.genetically_confirmed ? 'Yes' : 'No'}</dd>
                </div>
              )}
            {item.match_basis && (
              <div className="flex gap-1">
                <dt className="font-medium">Match basis:</dt>
                <dd>{formatLabel(item.match_basis)}</dd>
              </div>
            )}
          </dl>
        </li>
      ))}
    </ul>
  );
}

export function KeyValueList({
  entries,
  emptyText = 'None reported.',
  className = '',
}: {
  entries: Array<[string, string]>;
  emptyText?: string;
  className?: string;
}) {
  if (entries.length === 0) {
    return <p className="text-sm text-gray-500">{emptyText}</p>;
  }
  return (
    <dl className={`grid grid-cols-1 gap-x-4 gap-y-1 text-sm sm:grid-cols-2 ${className}`}>
      {entries.map(([key, value]) => (
        <div key={key} className="flex flex-wrap gap-1">
          <dt className="font-medium text-gray-600">
            {key.replaceAll('_', ' ')}:
          </dt>
          <dd className="break-all text-gray-900">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export { BulletList };
