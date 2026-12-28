import type { PRSResponse } from './prsTypes';
import PRSUploadCard from './PRSUploadCard';
import PRSResultsSection from './PRSResultsSection';

interface PRSSectionProps {
  patientId: string;
  selectedVcf: File | null;
  onVcfChange: (file: File | null) => void;
  loading: boolean;
  error: string | null;
  result: PRSResponse | null;
  onCalculate: () => void;
  onClear: () => void;
}

export default function PRSSection({
  patientId,
  selectedVcf,
  onVcfChange,
  loading,
  error,
  result,
  onCalculate,
  onClear,
}: PRSSectionProps) {
  return (
    <div className="flex flex-col gap-4">
      <PRSUploadCard
        patientId={patientId}
        selectedVcf={selectedVcf}
        onVcfChange={onVcfChange}
        loading={loading}
        error={error}
        hasResult={!!result}
        onCalculate={onCalculate}
        onClear={onClear}
      />
      <PRSResultsSection result={result} />
    </div>
  );
}
