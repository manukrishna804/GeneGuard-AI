from __future__ import annotations

from .genetics_engine import (
    CarrierStatus,
    InheritanceMode,
    ParentGenotype,
    Sex,
)
from .schemas import Zygosity


def zygosity_to_genotype(
    zygosity: Zygosity,
    mode: InheritanceMode,
    sex: Sex,
) -> ParentGenotype:
    """
    Map a variant's zygosity to a parent genotype for the inheritance mode.

    Autosomal models:
        HETEROZYGOUS -> HET, HOMOZYGOUS -> HOM_ALT, otherwise UNKNOWN.
    X-linked models:
        Male HEMIZYGOUS or HOMOZYGOUS calls -> HEMI_ALT (a male alt call on
        chrX is hemizygous); female HETEROZYGOUS -> HET and HOMOZYGOUS ->
        HOM_ALT; unknown sex or incompatible calls -> UNKNOWN.
    Mitochondrial:
        HETEROZYGOUS, HOMOZYGOUS, HEMIZYGOUS, or HEMI call -> HET (variant
        present); otherwise UNKNOWN.
    """

    if mode in {
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        InheritanceMode.AUTOSOMAL_DOMINANT,
    }:
        if zygosity == Zygosity.HETEROZYGOUS:
            return ParentGenotype.HET
        if zygosity == Zygosity.HOMOZYGOUS:
            return ParentGenotype.HOM_ALT
        return ParentGenotype.UNKNOWN

    if mode in {
        InheritanceMode.X_LINKED_RECESSIVE,
        InheritanceMode.X_LINKED_DOMINANT,
    }:
        if sex == Sex.UNKNOWN:
            return ParentGenotype.UNKNOWN

        if sex == Sex.MALE:
            if zygosity in {
                Zygosity.HEMIZYGOUS,
                Zygosity.HOMOZYGOUS,
            }:
                return ParentGenotype.HEMI_ALT
            return ParentGenotype.UNKNOWN

        if sex == Sex.FEMALE:
            if zygosity == Zygosity.HETEROZYGOUS:
                return ParentGenotype.HET
            if zygosity == Zygosity.HOMOZYGOUS:
                return ParentGenotype.HOM_ALT
            return ParentGenotype.UNKNOWN

        return ParentGenotype.UNKNOWN

    if mode == InheritanceMode.MITOCHONDRIAL:
        if zygosity in {
            Zygosity.HETEROZYGOUS,
            Zygosity.HOMOZYGOUS,
            Zygosity.HEMIZYGOUS,
        }:
            return ParentGenotype.HET
        return ParentGenotype.UNKNOWN

    return ParentGenotype.UNKNOWN


def genotype_label(
    genotype: ParentGenotype,
    mode: InheritanceMode,
) -> str:
    """
    Return a display label for a parental genotype consistent with the
    legacy risk-pipeline status strings.
    """

    if genotype == ParentGenotype.UNKNOWN:
        return "unknown"

    if mode == InheritanceMode.AUTOSOMAL_RECESSIVE:
        if genotype == ParentGenotype.HOM_REF:
            return "unaffected"
        if genotype == ParentGenotype.HET:
            return "carrier"
        if genotype == ParentGenotype.HOM_ALT:
            return "affected"
        return "unknown"

    if mode == InheritanceMode.AUTOSOMAL_DOMINANT:
        if genotype == ParentGenotype.HOM_REF:
            return "unaffected"
        if genotype in {ParentGenotype.HET, ParentGenotype.HOM_ALT}:
            return "affected"
        return "unknown"

    if mode == InheritanceMode.X_LINKED_RECESSIVE:
        if genotype in {
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_REF,
        }:
            return "unaffected"
        if genotype == ParentGenotype.HET:
            return "carrier"
        if genotype in {
            ParentGenotype.HOM_ALT,
            ParentGenotype.HEMI_ALT,
        }:
            return "affected"
        return "unknown"

    if mode == InheritanceMode.X_LINKED_DOMINANT:
        if genotype in {
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_REF,
        }:
            return "unaffected"
        if genotype in {
            ParentGenotype.HET,
            ParentGenotype.HOM_ALT,
            ParentGenotype.HEMI_ALT,
        }:
            return "affected"
        return "unknown"

    if mode == InheritanceMode.MITOCHONDRIAL:
        if genotype == ParentGenotype.HOM_REF:
            return "unaffected"
        if genotype in {
            ParentGenotype.HET,
            ParentGenotype.HOM_ALT,
        }:
            return "variant present"
        return "unknown"

    return "unknown"


def zygosity_to_ar_status(zygosity: Zygosity) -> CarrierStatus:
    """
    Deprecated: use zygosity_to_genotype() instead.

    Retained for backward compatibility.

    Map zygosity to a simplified carrier status for an
    autosomal-recessive variant. Use zygosity_to_genotype instead.

    Heterozygous  -> Carrier
    Homozygous    -> Affected
    Unknown       -> Unknown
    Hemizygous    -> Unknown
    """

    if zygosity == Zygosity.HETEROZYGOUS:
        return CarrierStatus.CARRIER

    if zygosity == Zygosity.HOMOZYGOUS:
        return CarrierStatus.AFFECTED

    return CarrierStatus.UNKNOWN
