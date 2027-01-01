import type { FamilyMember } from '../../types/familyPedigree';

export const PEDIGREE_SYMBOL_HALF = 22;
export const PEDIGREE_ROW_HEIGHT = 168;
export const PEDIGREE_MEMBER_SPACING = 140;

const TOP_MARGIN = 64;
const BOTTOM_MARGIN = 88;
const EDGE_MARGIN = 80;
const COMPONENT_GAP = 184;
const SIBLING_DROP_OFFSET = 52;
const HALF_PARTNER_SPACING = PEDIGREE_MEMBER_SPACING / 2;
const MAX_SWEEPS = 60;
const EPSILON = 0.01;

export interface PedigreeLayoutNode {
  memberId: number;
  x: number;
  y: number;
  generation: number;
}

export type PedigreeLayoutLineKind = 'couple' | 'descent' | 'sibship' | 'child-drop';

export interface PedigreeLayoutLine {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  kind: PedigreeLayoutLineKind;
  unionKey: string;
}

export interface PedigreeLayoutSuccess {
  supported: true;
  width: number;
  height: number;
  generationCount: number;
  nodes: PedigreeLayoutNode[];
  lines: PedigreeLayoutLine[];
}

export interface PedigreeLayoutFailure {
  supported: false;
  reason: string;
}

export type PedigreeLayoutResult = PedigreeLayoutSuccess | PedigreeLayoutFailure;

interface Union {
  key: string;
  parentIds: number[];
  childrenIds: number[];
}

interface Unit {
  id: string;
  generation: number;
  memberIds: number[];
  isCouple: boolean;
}

interface ComponentPosition {
  memberId: number;
  x: number;
  y: number;
  generation: number;
}

interface ComponentLayoutSuccess {
  supported: true;
  nodes: PedigreeLayoutNode[];
  lines: PedigreeLayoutLine[];
  minX: number;
  maxX: number;
  maxGeneration: number;
}

type ComponentLayoutResult = ComponentLayoutSuccess | PedigreeLayoutFailure;

interface PavaBlock {
  start: number;
  end: number;
  sum: number;
  count: number;
}

function failure(reason: string): PedigreeLayoutFailure {
  return { supported: false, reason };
}

function minimumMemberId(members: FamilyMember[]): number {
  let minimum = Number.POSITIVE_INFINITY;
  for (const member of members) {
    minimum = Math.min(minimum, member.id);
  }
  return minimum;
}

function sexRank(sex: FamilyMember['sex']): number {
  if (sex === 'male') return 0;
  if (sex === 'female') return 1;
  return 2;
}

function segmentsIntersect(a: PedigreeLayoutLine, b: PedigreeLayoutLine): boolean {
  const aMinX = Math.min(a.x1, a.x2);
  const aMaxX = Math.max(a.x1, a.x2);
  const aMinY = Math.min(a.y1, a.y2);
  const aMaxY = Math.max(a.y1, a.y2);
  const bMinX = Math.min(b.x1, b.x2);
  const bMaxX = Math.max(b.x1, b.x2);
  const bMinY = Math.min(b.y1, b.y2);
  const bMaxY = Math.max(b.y1, b.y2);

  if (aMaxX < bMinX - EPSILON || bMaxX < aMinX - EPSILON) return false;
  if (aMaxY < bMinY - EPSILON || bMaxY < aMinY - EPSILON) return false;
  return true;
}

function validateLines(lines: PedigreeLayoutLine[]): PedigreeLayoutFailure | null {
  for (let i = 0; i < lines.length; i += 1) {
    for (let j = i + 1; j < lines.length; j += 1) {
      const first = lines[i];
      const second = lines[j];
      if (first.unionKey === second.unionKey) continue;
      if (segmentsIntersect(first, second)) {
        return failure(
          'Connections from different families could not be drawn without touching or overlapping.',
        );
      }
    }
  }
  return null;
}

function unitExtent(unit: Unit): number {
  return unit.isCouple ? HALF_PARTNER_SPACING : 0;
}

function projectRow(
  row: Unit[],
  desiredCenters: number[],
  unitCenter: Map<string, number>,
): number {
  const count = row.length;
  if (count === 0) return 0;

  const cumulative: number[] = new Array<number>(count).fill(0);
  for (let i = 1; i < count; i += 1) {
    cumulative[i] =
      cumulative[i - 1] +
      unitExtent(row[i - 1]) +
      PEDIGREE_MEMBER_SPACING +
      unitExtent(row[i]);
  }

  const raw = desiredCenters.map((center, index) => center - cumulative[index]);
  const blocks: PavaBlock[] = [];

  for (let i = 0; i < count; i += 1) {
    blocks.push({ start: i, end: i, sum: raw[i], count: 1 });
    while (blocks.length >= 2) {
      const last = blocks[blocks.length - 1];
      const previous = blocks[blocks.length - 2];
      if (previous.sum / previous.count <= last.sum / last.count + 1e-12) break;
      previous.end = last.end;
      previous.sum += last.sum;
      previous.count += last.count;
      blocks.pop();
    }
  }

  const fitted: number[] = new Array<number>(count).fill(0);
  for (const block of blocks) {
    const average = block.sum / block.count;
    for (let i = block.start; i <= block.end; i += 1) {
      fitted[i] = average + cumulative[i];
    }
  }

  let maxMove = 0;
  for (let i = 0; i < count; i += 1) {
    const unitId = row[i].id;
    const oldCenter = unitCenter.get(unitId) ?? 0;
    unitCenter.set(unitId, fitted[i]);
    maxMove = Math.max(maxMove, Math.abs(fitted[i] - oldCenter));
  }
  return maxMove;
}

function layoutComponent(
  componentMembers: FamilyMember[],
  componentUnions: Union[],
  byId: ReadonlyMap<number, FamilyMember>,
  originUnionByChild: ReadonlyMap<number, Union>,
): ComponentLayoutResult {
  const memberIds = new Set(componentMembers.map((member) => member.id));

  // Exact generation constraints: parent/child differ by 1, partners share a row.
  const generation = new Map<number, number>();
  const adjacency = new Map<number, Array<{ to: number; delta: number }>>();
  for (const member of componentMembers) {
    adjacency.set(member.id, []);
  }
  const addGenerationEdge = (from: number, to: number, delta: number) => {
    adjacency.get(from)?.push({ to, delta });
  };

  for (const union of componentUnions) {
    for (const childId of union.childrenIds) {
      for (const parentId of union.parentIds) {
        addGenerationEdge(parentId, childId, 1);
        addGenerationEdge(childId, parentId, -1);
      }
    }
    if (union.parentIds.length === 2) {
      const [first, second] = union.parentIds;
      addGenerationEdge(first, second, 0);
      addGenerationEdge(second, first, 0);
    }
  }

  for (const member of componentMembers) {
    if (generation.has(member.id)) continue;
    generation.set(member.id, 0);
    const queue: number[] = [member.id];
    let head = 0;
    while (head < queue.length) {
      const current = queue[head];
      head += 1;
      const currentGeneration = generation.get(current) ?? 0;
      for (const edge of adjacency.get(current) ?? []) {
        const expected = currentGeneration + edge.delta;
        const existing = generation.get(edge.to);
        if (existing === undefined) {
          generation.set(edge.to, expected);
          queue.push(edge.to);
        } else if (Math.abs(existing - expected) > 1e-9) {
          return failure(
            'Parent, partner, and child links cannot be placed in consistent generations.',
          );
        }
      }
    }
  }

  let minimumGeneration = Number.POSITIVE_INFINITY;
  let maximumGeneration = 0;
  for (const member of componentMembers) {
    const value = generation.get(member.id) ?? 0;
    minimumGeneration = Math.min(minimumGeneration, value);
    maximumGeneration = Math.max(maximumGeneration, value);
  }
  for (const member of componentMembers) {
    generation.set(member.id, (generation.get(member.id) ?? 0) - minimumGeneration);
  }

  for (const union of componentUnions) {
    const parentGeneration = generation.get(union.parentIds[0]) ?? 0;
    for (const parentId of union.parentIds) {
      if ((generation.get(parentId) ?? 0) !== parentGeneration) {
        return failure('Partners could not be aligned on the same generation row.');
      }
    }
    for (const childId of union.childrenIds) {
      if ((generation.get(childId) ?? 0) !== parentGeneration + 1) {
        return failure('A child could not be placed directly below its recorded parents.');
      }
    }
  }

  const units: Unit[] = [];
  const memberUnit = new Map<number, Unit>();
  const parentUnitByUnion = new Map<string, Unit>();
  const unionsByParentUnit = new Map<string, Union[]>();

  for (const union of componentUnions) {
    if (union.parentIds.length !== 2) continue;
    const [first, second] = union.parentIds;
    const unit: Unit = {
      id: `couple:${union.key}`,
      generation: generation.get(first) ?? 0,
      memberIds: [first, second],
      isCouple: true,
    };
    units.push(unit);
    memberUnit.set(first, unit);
    memberUnit.set(second, unit);
  }

  for (const member of componentMembers) {
    if (memberUnit.has(member.id)) continue;
    const unit: Unit = {
      id: `single:${member.id}`,
      generation: generation.get(member.id) ?? 0,
      memberIds: [member.id],
      isCouple: false,
    };
    units.push(unit);
    memberUnit.set(member.id, unit);
  }

  for (const union of componentUnions) {
    const firstParentId = union.parentIds[0];
    const parentUnit = memberUnit.get(firstParentId);
    if (!parentUnit || !memberIds.has(firstParentId)) {
      return failure('A parent link references a family member that is not present.');
    }
    parentUnitByUnion.set(union.key, parentUnit);
    const existing = unionsByParentUnit.get(parentUnit.id) ?? [];
    existing.push(union);
    unionsByParentUnit.set(parentUnit.id, existing);
  }

  const rowUnits: Unit[][] = Array.from(
    { length: maximumGeneration + 1 },
    () => [],
  );
  for (const unit of units) {
    rowUnits[unit.generation].push(unit);
  }
  for (const row of rowUnits) {
    row.sort((a, b) => {
      const aMin = Math.min(...a.memberIds);
      const bMin = Math.min(...b.memberIds);
      return aMin - bMin;
    });
  }

  const unitPositions = new Map<string, number>();
  const refreshUnitPositions = () => {
    for (const row of rowUnits) {
      row.forEach((unit, index) => {
        unitPositions.set(unit.id, index);
      });
    }
  };
  refreshUnitPositions();

  const sortRow = (row: Unit[], keys: Map<string, number>): boolean => {
    const previousOrder = new Map<string, number>();
    row.forEach((unit, index) => previousOrder.set(unit.id, index));
    const before = row.map((unit) => unit.id);
    row.sort((a, b) => {
      const aKey = keys.get(a.id) ?? 0;
      const bKey = keys.get(b.id) ?? 0;
      if (Math.abs(aKey - bKey) > 1e-9) return aKey - bKey;
      return (previousOrder.get(a.id) ?? 0) - (previousOrder.get(b.id) ?? 0);
    });
    row.forEach((unit, index) => unitPositions.set(unit.id, index));
    return row.some((unit, index) => unit.id !== before[index]);
  };

  for (let pass = 0; pass < 8; pass += 1) {
    let changed = false;

    // Downward sweep: place family units under the units that contain their parents.
    for (let rowIndex = 1; rowIndex <= maximumGeneration; rowIndex += 1) {
      const row = rowUnits[rowIndex];
      const keys = new Map<string, number>();
      for (const unit of row) {
        const neighborIndices: number[] = [];
        for (const memberId of unit.memberIds) {
          const origin = originUnionByChild.get(memberId);
          if (!origin) continue;
          const parentUnit = parentUnitByUnion.get(origin.key);
          if (parentUnit) {
            neighborIndices.push(unitPositions.get(parentUnit.id) ?? 0);
          }
        }
        const fallback = unitPositions.get(unit.id) ?? 0;
        keys.set(
          unit.id,
          neighborIndices.length > 0
            ? neighborIndices.reduce((total, value) => total + value, 0) /
                neighborIndices.length
            : fallback,
        );
      }
      if (sortRow(row, keys)) changed = true;
    }

    // Upward sweep: center parent units over the units containing their children.
    for (let rowIndex = maximumGeneration - 1; rowIndex >= 0; rowIndex -= 1) {
      const row = rowUnits[rowIndex];
      const keys = new Map<string, number>();
      for (const unit of row) {
        const neighborIndices = new Set<number>();
        for (const union of unionsByParentUnit.get(unit.id) ?? []) {
          for (const childId of union.childrenIds) {
            const childUnit = memberUnit.get(childId);
            if (childUnit) {
              neighborIndices.add(unitPositions.get(childUnit.id) ?? 0);
            }
          }
        }
        const fallback = unitPositions.get(unit.id) ?? 0;
        const values = [...neighborIndices];
        keys.set(
          unit.id,
          values.length > 0
            ? values.reduce((total, value) => total + value, 0) / values.length
            : fallback,
        );
      }
      if (sortRow(row, keys)) changed = true;
    }

    if (!changed) break;
  }

  // Orient each couple so the partner from the left-hand family sits on the left.
  for (const unit of units) {
    if (!unit.isCouple) continue;
    const [first, second] = unit.memberIds;
    const firstMember = byId.get(first);
    const secondMember = byId.get(second);
    if (!firstMember || !secondMember) {
      return failure('A family member could not be resolved while drawing the chart.');
    }

    const parentUnitIndex = (memberId: number): number | null => {
      const origin = originUnionByChild.get(memberId);
      if (!origin) return null;
      const parentUnit = parentUnitByUnion.get(origin.key);
      if (!parentUnit) return null;
      return unitPositions.get(parentUnit.id) ?? null;
    };

    const firstIndex = parentUnitIndex(first);
    const secondIndex = parentUnitIndex(second);
    let leftId = first;
    let rightId = second;

    if (firstIndex !== null && secondIndex !== null && firstIndex !== secondIndex) {
      if (firstIndex > secondIndex) {
        leftId = second;
        rightId = first;
      }
    } else if (sexRank(firstMember.sex) !== sexRank(secondMember.sex)) {
      if (sexRank(firstMember.sex) > sexRank(secondMember.sex)) {
        leftId = second;
        rightId = first;
      }
    } else if (first > second) {
      leftId = second;
      rightId = first;
    }
    unit.memberIds = [leftId, rightId];
  }

  const memberOffset = new Map<number, number>();
  for (const unit of units) {
    if (unit.isCouple) {
      memberOffset.set(unit.memberIds[0], -HALF_PARTNER_SPACING);
      memberOffset.set(unit.memberIds[1], HALF_PARTNER_SPACING);
    } else {
      memberOffset.set(unit.memberIds[0], 0);
    }
  }

  const unitCenter = new Map<string, number>();
  for (const row of rowUnits) {
    let cursor = 0;
    row.forEach((unit, index) => {
      if (index > 0) {
        cursor +=
          unitExtent(row[index - 1]) +
          PEDIGREE_MEMBER_SPACING +
          unitExtent(unit);
      }
      unitCenter.set(unit.id, cursor);
    });
  }

  const memberX = (memberId: number): number => {
    const unit = memberUnit.get(memberId);
    if (!unit) return 0;
    return (unitCenter.get(unit.id) ?? 0) + (memberOffset.get(memberId) ?? 0);
  };

  const updateRow = (rowIndex: number): number => {
    const row = rowUnits[rowIndex];
    const desired: number[] = [];
    for (const unit of row) {
      let targetSum = 0;
      let targetCount = 0;

      for (const union of unionsByParentUnit.get(unit.id) ?? []) {
        if (union.childrenIds.length === 0) continue;
        let childSum = 0;
        for (const childId of union.childrenIds) {
          childSum += memberX(childId);
        }
        targetSum += childSum / union.childrenIds.length;
        targetCount += 1;
      }

      for (const memberId of unit.memberIds) {
        const origin = originUnionByChild.get(memberId);
        if (!origin) continue;
        const parentUnit = parentUnitByUnion.get(origin.key);
        if (!parentUnit) continue;
        const parentCenter = unitCenter.get(parentUnit.id) ?? 0;
        targetSum += parentCenter - (memberOffset.get(memberId) ?? 0);
        targetCount += 1;
      }

      desired.push(
        targetCount > 0
          ? targetSum / targetCount
          : (unitCenter.get(unit.id) ?? 0),
      );
    }
    return projectRow(row, desired, unitCenter);
  };

  for (let sweep = 0; sweep < MAX_SWEEPS; sweep += 1) {
    let maxMove = 0;
    if (sweep % 2 === 0) {
      for (let rowIndex = 0; rowIndex <= maximumGeneration; rowIndex += 1) {
        maxMove = Math.max(maxMove, updateRow(rowIndex));
      }
    } else {
      for (let rowIndex = maximumGeneration; rowIndex >= 0; rowIndex -= 1) {
        maxMove = Math.max(maxMove, updateRow(rowIndex));
      }
    }
    if (sweep > 1 && maxMove < 0.01) break;
  }

  const positions = new Map<number, ComponentPosition>();
  for (const unit of units) {
    for (const memberId of unit.memberIds) {
      const x = (unitCenter.get(unit.id) ?? 0) + (memberOffset.get(memberId) ?? 0);
      const y = TOP_MARGIN + unit.generation * PEDIGREE_ROW_HEIGHT;
      if (!Number.isFinite(x) || !Number.isFinite(y)) {
        return failure('The pedigree could not be positioned with finite coordinates.');
      }
      positions.set(memberId, {
        memberId,
        x,
        y,
        generation: unit.generation,
      });
    }
  }

  if (positions.size !== componentMembers.length) {
    return failure('A family member could not be placed in the pedigree chart.');
  }

  const rowsByGeneration = new Map<number, ComponentPosition[]>();
  for (const position of positions.values()) {
    const row = rowsByGeneration.get(position.generation) ?? [];
    row.push(position);
    rowsByGeneration.set(position.generation, row);
  }
  for (const row of rowsByGeneration.values()) {
    row.sort((a, b) => a.x - b.x);
    for (let i = 1; i < row.length; i += 1) {
      if (row[i].x - row[i - 1].x < PEDIGREE_MEMBER_SPACING - EPSILON) {
        return failure('Family members could not be spaced without overlapping.');
      }
    }
  }

  const lines: PedigreeLayoutLine[] = [];
  for (const union of componentUnions) {
    const parentPositions = union.parentIds
      .map((id) => positions.get(id))
      .filter((position): position is ComponentPosition => position !== undefined);
    const childPositions = union.childrenIds
      .map((id) => positions.get(id))
      .filter((position): position is ComponentPosition => position !== undefined);

    if (parentPositions.length === 0 || childPositions.length === 0) {
      return failure('A family connection could not be resolved while drawing the chart.');
    }

    if (parentPositions.length === 2) {
      const [first, second] = parentPositions;
      lines.push({
        x1: first.x,
        y1: first.y,
        x2: second.x,
        y2: second.y,
        kind: 'couple',
        unionKey: union.key,
      });
    }

    const anchorX =
      parentPositions.length === 2
        ? (parentPositions[0].x + parentPositions[1].x) / 2
        : parentPositions[0].x;
    const startY = parentPositions[0].y;
    const childY = childPositions[0].y;
    const sibshipY = childY - SIBLING_DROP_OFFSET;

    lines.push({
      x1: anchorX,
      y1: startY,
      x2: anchorX,
      y2: sibshipY,
      kind: 'descent',
      unionKey: union.key,
    });

    let spanMin = anchorX;
    let spanMax = anchorX;
    for (const child of childPositions) {
      spanMin = Math.min(spanMin, child.x);
      spanMax = Math.max(spanMax, child.x);
    }
    if (spanMax - spanMin > EPSILON) {
      lines.push({
        x1: spanMin,
        y1: sibshipY,
        x2: spanMax,
        y2: sibshipY,
        kind: 'sibship',
        unionKey: union.key,
      });
    }

    for (const child of childPositions) {
      const childTop = child.y - PEDIGREE_SYMBOL_HALF;
      if (childTop <= sibshipY + EPSILON) {
        return failure('A child connection could not be drawn below its parents.');
      }
      lines.push({
        x1: child.x,
        y1: sibshipY,
        x2: child.x,
        y2: childTop,
        kind: 'child-drop',
        unionKey: union.key,
      });
    }
  }

  const nodes: PedigreeLayoutNode[] = [...positions.values()].map((position) => ({
    memberId: position.memberId,
    x: position.x,
    y: position.y,
    generation: position.generation,
  }));

  let minX = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  for (const node of nodes) {
    minX = Math.min(minX, node.x);
    maxX = Math.max(maxX, node.x);
  }

  return {
    supported: true,
    nodes,
    lines,
    minX,
    maxX,
    maxGeneration: maximumGeneration,
  };
}

export function layoutPedigree(members: FamilyMember[]): PedigreeLayoutResult {
  if (members.length === 0) {
    return {
      supported: true,
      width: 320,
      height: 180,
      generationCount: 0,
      nodes: [],
      lines: [],
    };
  }

  const byId = new Map<number, FamilyMember>();
  for (const member of members) {
    if (byId.has(member.id)) {
      return failure('Duplicate family member identifiers were provided.');
    }
    byId.set(member.id, member);
  }

  for (const member of members) {
    if (member.mother_id === member.id || member.father_id === member.id) {
      return failure('A family member cannot be their own parent.');
    }
    if (
      member.mother_id !== null &&
      member.father_id !== null &&
      member.mother_id === member.father_id
    ) {
      return failure('A family member cannot have the same person as both parents.');
    }
    if (member.mother_id !== null && !byId.has(member.mother_id)) {
      return failure('A parent link references a family member that is not present.');
    }
    if (member.father_id !== null && !byId.has(member.father_id)) {
      return failure('A parent link references a family member that is not present.');
    }
  }

  const unionMap = new Map<string, Union>();
  const originUnionByChild = new Map<number, Union>();

  for (const member of members) {
    const parents: number[] = [];
    if (member.mother_id !== null) parents.push(member.mother_id);
    if (member.father_id !== null) parents.push(member.father_id);
    if (parents.length === 0) continue;

    const sortedParents = [...parents].sort((a, b) => a - b);
    const key = sortedParents.join('-');
    let union = unionMap.get(key);
    if (!union) {
      union = { key, parentIds: sortedParents, childrenIds: [] };
      unionMap.set(key, union);
    }
    union.childrenIds.push(member.id);
    originUnionByChild.set(member.id, union);
  }

  const parentUnionByMember = new Map<number, string>();
  for (const union of unionMap.values()) {
    for (const parentId of union.parentIds) {
      const existing = parentUnionByMember.get(parentId);
      if (existing !== undefined && existing !== union.key) {
        return failure(
          'A family member has children with more than one partner or different parent combinations (multiple partners are not supported).',
        );
      }
      parentUnionByMember.set(parentId, union.key);
    }
  }

  const ancestorCache = new Map<number, Set<number>>();
  const computeAncestors = (
    memberId: number,
    visiting: Set<number>,
  ): Set<number> | null => {
    const cached = ancestorCache.get(memberId);
    if (cached) return cached;
    if (visiting.has(memberId)) return null;
    visiting.add(memberId);

    const result = new Set<number>();
    const origin = originUnionByChild.get(memberId);
    if (origin) {
      for (const parentId of origin.parentIds) {
        if (visiting.has(parentId)) return null;
        result.add(parentId);
        const nested = computeAncestors(parentId, visiting);
        if (!nested) return null;
        for (const ancestor of nested) {
          result.add(ancestor);
        }
      }
    }

    visiting.delete(memberId);
    ancestorCache.set(memberId, result);
    return result;
  };

  for (const member of members) {
    if (!computeAncestors(member.id, new Set<number>())) {
      return failure('Parent links form a cycle and cannot be drawn.');
    }
  }

  for (const union of unionMap.values()) {
    if (union.parentIds.length !== 2) continue;
    const [first, second] = union.parentIds;
    const firstAncestors = ancestorCache.get(first);
    const secondAncestors = ancestorCache.get(second);
    if (!firstAncestors || !secondAncestors) {
      return failure('Parent links form a cycle and cannot be drawn.');
    }
    if (
      firstAncestors.has(second) ||
      secondAncestors.has(first) ||
      [...firstAncestors].some((ancestor) => secondAncestors.has(ancestor))
    ) {
      return failure(
        'Related parents (parents who share an ancestor) are not supported in this chart.',
      );
    }
  }

  // Connected family groups are laid out independently and separated horizontally.
  const memberIndex = new Map<number, number>();
  members.forEach((member, index) => memberIndex.set(member.id, index));
  const dsu = members.map((_, index) => index);

  const find = (index: number): number => {
    let current = index;
    while (dsu[current] !== current) {
      dsu[current] = dsu[dsu[current]];
      current = dsu[current];
    }
    return current;
  };
  const unionIndices = (a: number, b: number) => {
    const rootA = find(a);
    const rootB = find(b);
    if (rootA !== rootB) dsu[rootB] = rootA;
  };

  for (const union of unionMap.values()) {
    const firstIndex = memberIndex.get(union.parentIds[0]);
    if (firstIndex === undefined) continue;
    for (const parentId of union.parentIds.slice(1)) {
      const parentIndex = memberIndex.get(parentId);
      if (parentIndex !== undefined) unionIndices(firstIndex, parentIndex);
    }
    for (const childId of union.childrenIds) {
      const childIndex = memberIndex.get(childId);
      if (childIndex !== undefined) unionIndices(firstIndex, childIndex);
    }
  }

  const componentMap = new Map<
    number,
    { members: FamilyMember[]; unions: Union[] }
  >();
  for (const member of members) {
    const index = memberIndex.get(member.id);
    if (index === undefined) continue;
    const root = find(index);
    const component = componentMap.get(root) ?? { members: [], unions: [] };
    component.members.push(member);
    componentMap.set(root, component);
  }
  for (const union of unionMap.values()) {
    const firstIndex = memberIndex.get(union.parentIds[0]);
    if (firstIndex === undefined) continue;
    const root = find(firstIndex);
    const component = componentMap.get(root);
    if (component) component.unions.push(union);
  }

  const components = [...componentMap.values()].sort((a, b) => {
    const aMin = minimumMemberId(a.members);
    const bMin = minimumMemberId(b.members);
    return aMin - bMin;
  });

  const componentLayouts: ComponentLayoutSuccess[] = [];
  for (const component of components) {
    const result = layoutComponent(
      component.members,
      component.unions,
      byId,
      originUnionByChild,
    );
    if (!result.supported) return result;
    componentLayouts.push(result);
  }

  const nodes: PedigreeLayoutNode[] = [];
  const lines: PedigreeLayoutLine[] = [];
  let cursor = 0;
  let overallMaxGeneration = 0;

  for (const component of componentLayouts) {
    const shift = cursor - component.minX;
    for (const node of component.nodes) {
      nodes.push({ ...node, x: node.x + shift });
    }
    for (const line of component.lines) {
      lines.push({ ...line, x1: line.x1 + shift, x2: line.x2 + shift });
    }
    cursor += component.maxX - component.minX + COMPONENT_GAP;
    overallMaxGeneration = Math.max(
      overallMaxGeneration,
      component.maxGeneration,
    );
  }

  const contentMaxX = cursor - COMPONENT_GAP;
  for (const node of nodes) {
    node.x += EDGE_MARGIN;
  }
  for (const line of lines) {
    line.x1 += EDGE_MARGIN;
    line.x2 += EDGE_MARGIN;
  }

  const placedIds = new Set(nodes.map((node) => node.memberId));
  if (placedIds.size !== members.length || nodes.length !== members.length) {
    return failure('Every family member could not be placed in the pedigree chart.');
  }
  for (const member of members) {
    if (!placedIds.has(member.id)) {
      return failure('Every family member could not be placed in the pedigree chart.');
    }
  }

  const rows = new Map<number, PedigreeLayoutNode[]>();
  for (const node of nodes) {
    const row = rows.get(node.generation) ?? [];
    row.push(node);
    rows.set(node.generation, row);
  }
  for (const row of rows.values()) {
    row.sort((a, b) => a.x - b.x);
    for (let i = 1; i < row.length; i += 1) {
      if (row[i].x - row[i - 1].x < PEDIGREE_MEMBER_SPACING - EPSILON) {
        return failure('Family members could not be spaced without overlapping.');
      }
    }
  }

  const lineFailure = validateLines(lines);
  if (lineFailure) return lineFailure;

  return {
    supported: true,
    width: contentMaxX + EDGE_MARGIN * 2,
    height:
      TOP_MARGIN + overallMaxGeneration * PEDIGREE_ROW_HEIGHT + BOTTOM_MARGIN,
    generationCount: overallMaxGeneration + 1,
    nodes,
    lines,
  };
}
