import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent } from 'react';

interface PRSUploadCardProps {
  patientId: string;
  selectedVcf: File | null;
  onVcfChange: (file: File | null) => void;
  loading: boolean;
  error: string | null;
  hasResult: boolean;
  onCalculate: () => void;
  onClear: () => void;
}

export default function PRSUploadCard({
  patientId,
  selectedVcf,
  onVcfChange,
  loading,
  error,
  hasResult,
  onCalculate,
  onClear,
}: PRSUploadCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [fileError, setFileError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedVcf && inputRef.current) {
      inputRef.current.value = '';
    }
  }, [selectedVcf]);

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const nextFile = event.target.files?.[0] ?? null;
    setFileError(null);

    if (!nextFile) {
      onVcfChange(null);
      return;
    }

    if (!nextFile.name.toLowerCase().endsWith('.vcf.gz')) {
      setFileError('PRS requires a compressed VCF (.vcf.gz).');
      onVcfChange(null);
      if (inputRef.current) inputRef.current.value = '';
      return;
    }

    onVcfChange(nextFile);
  };

  const canCalculate = !!patientId && !!selectedVcf && !loading;
  const canClear = !loading && (!!selectedVcf || !!error || hasResult);

  return (
    <div className="bg-white border border-gray-200 rounded-xl p-6 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4 mb-4">
        <div>
          <h2 className="font-semibold text-gray-900 flex items-center gap-2">
            <span className="material-symbols-outlined text-primary">genetics</span>
            Polygenic Risk Score (PRS)
          </h2>
          <p className="text-xs text-gray-500 mt-1">
            Decision-support only, not a diagnosis.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onClear}
            disabled={!canClear}
            className="text-xs text-gray-600 border border-gray-200 px-3 py-1.5 rounded-lg hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            Clear PRS
          </button>
        </div>
      </div>

      <div className="flex flex-col gap-3">
        {!patientId && (
          <p className="text-xs text-gray-500 bg-gray-50 border border-gray-100 rounded px-3 py-2">
            Select a patient first to calculate PRS.
          </p>
        )}

        <div>
          <label
            htmlFor="prsVcf"
            className="text-[11px] text-gray-500 font-medium block mb-1"
          >
            Genotype VCF (.vcf.gz)
          </label>
          <input
            ref={inputRef}
            id="prsVcf"
            type="file"
            accept=".vcf.gz"
            disabled={!patientId || loading}
            onChange={handleFileChange}
            className="block w-full text-sm text-gray-700 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-gray-50 file:text-primary hover:file:bg-gray-100 disabled:opacity-50"
          />
          {selectedVcf && (
            <p className="mt-2 text-xs text-gray-500">
              Selected: <span className="font-medium text-gray-700">{selectedVcf.name}</span>
            </p>
          )}
          <p className="mt-2 text-xs text-gray-500">
            No index file is required. PRS calculation is independent of the WES PDF report.
          </p>
        </div>

        {fileError && (
          <p className="text-xs text-red-700 flex items-center gap-1">
            <span className="material-symbols-outlined text-sm text-red-500">error</span>
            {fileError}
          </p>
        )}

        {error && (
          <div className="bg-red-50 border border-red-200 rounded-lg p-3 flex items-start gap-2">
            <span className="material-symbols-outlined text-red-500 text-sm mt-0.5">error</span>
            <div>
              <p className="font-semibold text-red-800 text-xs">PRS calculation failed</p>
              <p className="text-xs text-red-700 mt-0.5">{error}</p>
            </div>
          </div>
        )}

        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={onCalculate}
            disabled={!canCalculate}
            className="bg-primary hover:bg-[#005049] disabled:opacity-40 disabled:cursor-not-allowed text-white font-semibold text-sm px-6 py-2.5 rounded-lg shadow-sm transition-colors flex items-center gap-2"
          >
            <span className="material-symbols-outlined text-lg">science</span>
            {loading ? 'Calculating PRS…' : 'Calculate PRS'}
          </button>
          {!patientId ? (
            <p className="text-xs text-gray-400">Select a patient first.</p>
          ) : !selectedVcf ? (
            <p className="text-xs text-gray-400">Select a .vcf.gz file.</p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
