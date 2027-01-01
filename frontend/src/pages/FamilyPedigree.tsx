import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent } from 'react';
import {
  FamilyPedigreeApiError,
  createFamilyMember,
  deleteFamilyMember,
  fetchPedigree,
  fetchPedigreeAnalysis,
  isFamilyPedigreeAbortError,
  listPatients,
  updateFamilyMember,
  updatePedigreeCondition,
} from '../api/familyPedigree';
import FamilyMemberForm from '../components/pedigree/FamilyMemberForm';
import FamilyMemberList from '../components/pedigree/FamilyMemberList';
import PedigreeAnalysisPanel from '../components/pedigree/PedigreeAnalysisPanel';
import PedigreeChart from '../components/pedigree/PedigreeChart';
import PedigreeConditionForm from '../components/pedigree/PedigreeConditionForm';
import { useAuth } from '../context/AuthContext';
import type {
  FamilyMember,
  FamilyMemberInput,
  PatientSummary,
  Pedigree,
  PedigreeAnalysis,
} from '../types/familyPedigree';

type MemberFormMode = 'closed' | 'add' | 'edit';

function getErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof FamilyPedigreeApiError && error.message) {
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export default function FamilyPedigree() {
  const { token } = useAuth();

  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [patientsLoading, setPatientsLoading] = useState(true);
  const [patientsError, setPatientsError] = useState<string | null>(null);
  const [patientsReloadKey, setPatientsReloadKey] = useState(0);
  const [selectedPatientId, setSelectedPatientId] = useState('');

  const [pedigree, setPedigree] = useState<Pedigree | null>(null);
  const [analysis, setAnalysis] = useState<PedigreeAnalysis | null>(null);
  const [conditionName, setConditionName] = useState('');
  const [dataLoading, setDataLoading] = useState(false);
  const [dataError, setDataError] = useState<string | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [savingCondition, setSavingCondition] = useState(false);
  const [savingMember, setSavingMember] = useState(false);
  const [memberFormMode, setMemberFormMode] = useState<MemberFormMode>('closed');
  const [editingMember, setEditingMember] = useState<FamilyMember | null>(null);

  const requestGenerationRef = useRef(0);
  const requestControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listPatients({ token, signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted) return;
        setPatients(data);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || isFamilyPedigreeAbortError(error)) return;
        setPatientsError(getErrorMessage(error, 'Patients could not be loaded.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setPatientsLoading(false);
      });
    return () => controller.abort();
  }, [token, patientsReloadKey]);

  useEffect(() => {
    return () => {
      requestGenerationRef.current += 1;
      requestControllerRef.current?.abort();
    };
  }, []);

  const isCurrentSession = (generation: number) =>
    requestGenerationRef.current === generation;

  const loadAnalysis = async (
    patientId: number,
    generation: number,
    signal: AbortSignal,
  ) => {
    if (!isCurrentSession(generation)) return;
    setAnalysisLoading(true);
    setAnalysisError(null);
    setAnalysis(null);
    try {
      const data = await fetchPedigreeAnalysis(patientId, { token, signal });
      if (!isCurrentSession(generation)) return;
      setAnalysis(data);
    } catch (error) {
      if (!isCurrentSession(generation) || isFamilyPedigreeAbortError(error)) return;
      setAnalysisError(getErrorMessage(error, 'Inheritance analysis could not be loaded.'));
    } finally {
      if (isCurrentSession(generation)) setAnalysisLoading(false);
    }
  };

  const loadPatientData = async (
    patientId: number,
    generation: number,
    signal: AbortSignal,
  ) => {
    setDataLoading(true);
    setDataError(null);
    try {
      const data = await fetchPedigree(patientId, { token, signal });
      if (!isCurrentSession(generation)) return;
      setPedigree(data);
      if (!data) {
        setConditionName('');
        setAnalysis(null);
        setAnalysisError(null);
        setAnalysisLoading(false);
        return;
      }
      setConditionName(data.condition_name);
      await loadAnalysis(patientId, generation, signal);
    } catch (error) {
      if (!isCurrentSession(generation) || isFamilyPedigreeAbortError(error)) return;
      setDataError(getErrorMessage(error, 'Pedigree data could not be loaded.'));
    } finally {
      if (isCurrentSession(generation)) setDataLoading(false);
    }
  };

  const resetPatientState = () => {
    setPedigree(null);
    setAnalysis(null);
    setConditionName('');
    setDataLoading(false);
    setDataError(null);
    setAnalysisLoading(false);
    setAnalysisError(null);
    setActionError(null);
    setSavingCondition(false);
    setSavingMember(false);
    setMemberFormMode('closed');
    setEditingMember(null);
  };

  const startPatientLoad = (nextPatientId: string) => {
    requestGenerationRef.current += 1;
    requestControllerRef.current?.abort();
    requestControllerRef.current = null;
    resetPatientState();

    if (!nextPatientId) return;

    const controller = new AbortController();
    requestControllerRef.current = controller;
    void loadPatientData(
      Number(nextPatientId),
      requestGenerationRef.current,
      controller.signal,
    );
  };

  const handlePatientChange = (event: ChangeEvent<HTMLSelectElement>) => {
    const nextPatientId = event.target.value;
    setSelectedPatientId(nextPatientId);
    startPatientLoad(nextPatientId);
  };

  const handleRetryPatientData = () => {
    if (!selectedPatientId || dataLoading) return;
    startPatientLoad(selectedPatientId);
  };

  const handleSaveCondition = async () => {
    if (!selectedPatientId || savingCondition || savingMember) return;
    const patientId = Number(selectedPatientId);
    const generation = requestGenerationRef.current;
    const signal = requestControllerRef.current?.signal;
    if (!signal) return;

    setSavingCondition(true);
    setActionError(null);
    try {
      const updated = await updatePedigreeCondition(patientId, conditionName, {
        token,
        signal,
      });
      if (!isCurrentSession(generation)) return;
      setPedigree(updated);
      setConditionName(updated.condition_name);
      await loadAnalysis(patientId, generation, signal);
    } catch (error) {
      if (!isCurrentSession(generation) || isFamilyPedigreeAbortError(error)) return;
      setActionError(getErrorMessage(error, 'Condition name could not be saved.'));
    } finally {
      if (isCurrentSession(generation)) setSavingCondition(false);
    }
  };

  const handleSaveMember = async (payload: FamilyMemberInput) => {
    if (
      !selectedPatientId ||
      !pedigree ||
      savingCondition ||
      savingMember ||
      memberFormMode === 'closed'
    ) {
      return;
    }

    const memberToEdit = memberFormMode === 'edit' ? editingMember : null;
    if (memberFormMode === 'edit' && !memberToEdit) return;

    const patientId = Number(selectedPatientId);
    const generation = requestGenerationRef.current;
    const signal = requestControllerRef.current?.signal;
    if (!signal) return;

    setSavingMember(true);
    setActionError(null);
    try {
      if (memberToEdit) {
        const updated = await updateFamilyMember(
          patientId,
          memberToEdit.id,
          payload,
          { token, signal },
        );
        if (!isCurrentSession(generation)) return;
        setPedigree((current) =>
          current
            ? {
                ...current,
                members: current.members.map((member) =>
                  member.id === updated.id ? updated : member,
                ),
              }
            : current,
        );
      } else {
        const created = await createFamilyMember(patientId, payload, {
          token,
          signal,
        });
        if (!isCurrentSession(generation)) return;
        setPedigree((current) =>
          current
            ? {
                ...current,
                members: [...current.members, created].sort((a, b) => a.id - b.id),
              }
            : current,
        );
      }

      setMemberFormMode('closed');
      setEditingMember(null);
      await loadAnalysis(patientId, generation, signal);
    } catch (error) {
      if (!isCurrentSession(generation) || isFamilyPedigreeAbortError(error)) return;
      setActionError(getErrorMessage(error, 'Family member could not be saved.'));
    } finally {
      if (isCurrentSession(generation)) setSavingMember(false);
    }
  };

  const handleDeleteMember = async (member: FamilyMember) => {
    if (!selectedPatientId || savingCondition || savingMember) return;
    if (
      !window.confirm(
        'Delete this family member? Any parent links from children to this member will be cleared.',
      )
    ) {
      return;
    }

    const patientId = Number(selectedPatientId);
    const generation = requestGenerationRef.current;
    const signal = requestControllerRef.current?.signal;
    if (!signal) return;

    setSavingMember(true);
    setActionError(null);
    try {
      await deleteFamilyMember(patientId, member.id, { token, signal });
      if (!isCurrentSession(generation)) return;
      setPedigree((current) =>
        current
          ? {
              ...current,
              members: current.members
                .filter((candidate) => candidate.id !== member.id)
                .map((candidate) => ({
                  ...candidate,
                  mother_id: candidate.mother_id === member.id ? null : candidate.mother_id,
                  father_id: candidate.father_id === member.id ? null : candidate.father_id,
                })),
            }
          : current,
      );
      setMemberFormMode('closed');
      setEditingMember(null);
      await loadAnalysis(patientId, generation, signal);
    } catch (error) {
      if (!isCurrentSession(generation) || isFamilyPedigreeAbortError(error)) return;
      setActionError(getErrorMessage(error, 'Family member could not be deleted.'));
    } finally {
      if (isCurrentSession(generation)) setSavingMember(false);
    }
  };

  const handleRetryAnalysis = () => {
    if (
      !selectedPatientId ||
      !pedigree ||
      savingCondition ||
      savingMember ||
      analysisLoading
    ) {
      return;
    }
    const signal = requestControllerRef.current?.signal;
    if (!signal) return;
    void loadAnalysis(Number(selectedPatientId), requestGenerationRef.current, signal);
  };

  const openAddForm = () => {
    setEditingMember(null);
    setMemberFormMode('add');
    setActionError(null);
  };

  const openEditForm = (member: FamilyMember) => {
    setEditingMember(member);
    setMemberFormMode('edit');
    setActionError(null);
  };

  const closeMemberForm = () => {
    setEditingMember(null);
    setMemberFormMode('closed');
    setActionError(null);
  };

  const selectedPatient =
    patients.find((patient) => String(patient.id) === selectedPatientId) ?? null;
  const mutationBusy = savingCondition || savingMember;

  return (
    <div className="flex h-full flex-col gap-6 pb-10">
      <div>
        <h1 className="text-3xl font-bold text-gray-900">Family Pedigree</h1>
        <p className="mt-1 text-gray-500">
          Family data entry and rule-based inheritance analysis
        </p>
      </div>

      <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
        <div className="flex max-w-xl flex-col gap-3">
          <label
            htmlFor="pedigree-patient-select"
            className="text-xs font-semibold uppercase tracking-wider text-gray-500"
          >
            Patient
          </label>
          <select
            id="pedigree-patient-select"
            value={selectedPatientId}
            onChange={handlePatientChange}
            disabled={patientsLoading}
            className="w-full rounded-lg border border-gray-200 bg-gray-50 px-4 py-2.5 text-sm text-gray-900 outline-none focus:border-primary focus:ring-1 focus:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
          >
            <option value="">
              {patientsLoading ? 'Loading patients…' : 'Select a patient'}
            </option>
            {patients.map((patient) => (
              <option key={patient.id} value={String(patient.id)}>
                {patient.full_name} (ID: {patient.id})
                {patient.age ? `, ${patient.age}y` : ''}
                {patient.gender ? `, ${patient.gender}` : ''}
              </option>
            ))}
          </select>

          {patientsError && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
            >
              <span className="flex items-start gap-2">
                <span className="material-symbols-outlined text-base" aria-hidden="true">
                  error
                </span>
                {patientsError}
              </span>
              <button
                type="button"
                onClick={() => {
                  setPatientsLoading(true);
                  setPatientsError(null);
                  setPatientsReloadKey((value) => value + 1);
                }}
                className="rounded-lg border border-red-200 bg-white px-3 py-1 text-xs font-medium text-red-700 hover:bg-red-100"
              >
                Retry
              </button>
            </div>
          )}

          {!patientsLoading && !patientsError && patients.length === 0 && (
            <p className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-600">
              No patients are available. Create a patient first.
            </p>
          )}

          {selectedPatient && (
            <p className="text-xs text-gray-500">
              Selected: <span className="font-semibold text-gray-700">{selectedPatient.full_name}</span>{' '}
              (ID: {selectedPatient.id})
            </p>
          )}
        </div>
      </section>

      {!selectedPatientId && (
        <div className="flex min-h-[320px] flex-col items-center justify-center rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
          <span className="material-symbols-outlined mb-3 text-4xl text-gray-400" aria-hidden="true">
            account_tree
          </span>
          <h2 className="font-medium text-gray-900">Select a patient</h2>
          <p className="mt-1 max-w-md text-sm text-gray-500">
            Choose a patient to enter family history, manage family members and view
            inheritance analysis.
          </p>
        </div>
      )}

      {selectedPatientId && dataLoading && (
        <div className="flex min-h-[320px] flex-col items-center justify-center rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
          <span
            className="material-symbols-outlined mb-2 animate-spin text-2xl text-primary"
            aria-hidden="true"
          >
            autorenew
          </span>
          <p className="text-sm text-gray-500">Loading pedigree data…</p>
        </div>
      )}

      {selectedPatientId && !dataLoading && dataError && (
        <div
          role="alert"
          className="flex min-h-[240px] flex-col items-center justify-center rounded-xl border border-red-200 bg-red-50 p-8 text-center"
        >
          <span className="material-symbols-outlined mb-2 text-3xl text-red-500" aria-hidden="true">
            error
          </span>
          <h2 className="font-semibold text-red-800">Pedigree data could not be loaded</h2>
          <p className="mt-1 max-w-md text-sm text-red-700">{dataError}</p>
          <button
            type="button"
            onClick={handleRetryPatientData}
            className="mt-4 rounded-lg border border-red-200 bg-white px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-100"
          >
            Retry
          </button>
        </div>
      )}

      {selectedPatientId && !dataLoading && !dataError && (
        <>
          <PedigreeConditionForm
            value={conditionName}
            onChange={setConditionName}
            onSubmit={() => {
              void handleSaveCondition();
            }}
            saving={savingCondition}
            hasPedigree={pedigree !== null}
          />

          {actionError && (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
            >
              <span className="material-symbols-outlined mt-0.5 text-lg text-red-500" aria-hidden="true">
                error
              </span>
              <p>{actionError}</p>
            </div>
          )}

          {pedigree ? (
            <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-gray-900">Family members</h2>
                  <p className="mt-1 text-sm text-gray-500">
                    {pedigree.members.length} {pedigree.members.length === 1 ? 'member' : 'members'}{' '}
                    recorded
                  </p>
                </div>
                <button
                  type="button"
                  onClick={openAddForm}
                  disabled={mutationBusy}
                  className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-[#005049] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span className="material-symbols-outlined text-lg" aria-hidden="true">
                    person_add
                  </span>
                  Add member
                </button>
              </div>

              {memberFormMode !== 'closed' && (
                <div className="mb-4">
                  <FamilyMemberForm
                    key={
                      memberFormMode === 'edit' && editingMember
                        ? `edit-${editingMember.id}`
                        : 'add'
                    }
                    mode={memberFormMode}
                    member={editingMember}
                    members={pedigree.members}
                    saving={savingMember}
                    onSubmit={(payload) => {
                      void handleSaveMember(payload);
                    }}
                    onCancel={closeMemberForm}
                  />
                </div>
              )}

              <FamilyMemberList
                members={pedigree.members}
                busy={mutationBusy}
                onEdit={openEditForm}
                onDelete={(member) => {
                  void handleDeleteMember(member);
                }}
              />
            </section>
          ) : (
            <div className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
              <span className="material-symbols-outlined mb-3 text-4xl text-gray-400" aria-hidden="true">
                family_history
              </span>
              <h2 className="font-medium text-gray-900">No pedigree yet</h2>
              <p className="mt-1 max-w-md text-sm text-gray-500">
                Save a condition name above to create this patient&apos;s pedigree, then add
                family members.
              </p>
            </div>
          )}

          {pedigree && <PedigreeChart members={pedigree.members} />}

          {!pedigree ? (
            <div className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
              <span className="material-symbols-outlined mb-3 text-4xl text-gray-400" aria-hidden="true">
                analytics
              </span>
              <h2 className="font-medium text-gray-900">No analysis yet</h2>
              <p className="mt-1 max-w-md text-sm text-gray-500">
                Create a pedigree and add family members to see rule-based inheritance
                pattern results.
              </p>
            </div>
          ) : analysisLoading ? (
            <div className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
              <span
                className="material-symbols-outlined mb-2 animate-spin text-2xl text-primary"
                aria-hidden="true"
              >
                autorenew
              </span>
              <p className="text-sm text-gray-500">Refreshing inheritance analysis…</p>
            </div>
          ) : analysisError ? (
            <div
              role="alert"
              className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-red-200 bg-red-50 p-8 text-center"
            >
              <span className="material-symbols-outlined mb-2 text-3xl text-red-500" aria-hidden="true">
                error
              </span>
              <h2 className="font-semibold text-red-800">Inheritance analysis could not be loaded</h2>
              <p className="mt-1 max-w-md text-sm text-red-700">{analysisError}</p>
              <button
                type="button"
                onClick={handleRetryAnalysis}
                className="mt-4 rounded-lg border border-red-200 bg-white px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-100"
              >
                Retry
              </button>
            </div>
          ) : analysis ? (
            <PedigreeAnalysisPanel analysis={analysis} members={pedigree.members} />
          ) : (
            <div className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
              <span className="material-symbols-outlined mb-3 text-4xl text-gray-400" aria-hidden="true">
                analytics
              </span>
              <h2 className="font-medium text-gray-900">No analysis available</h2>
              <p className="mt-1 max-w-md text-sm text-gray-500">
                Inheritance analysis will appear here once the pedigree is available.
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
