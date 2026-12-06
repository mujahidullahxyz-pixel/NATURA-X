"""Compact, reviewable pathway gene sets used for demo-scale enrichment.

These are curated subsets of canonical pathway membership (Reactome / KEGG
style names, HGNC symbols). They are intentionally small and bundled with the
repo so enrichment is reproducible offline. For production use, import full
guild gene sets from Reactome/GSEA and record the release version in the
analysis provenance.
"""

PATHWAY_SETS: dict[str, list[str]] = {
    "Apoptosis": [
        "BAX", "BAK1", "BCL2", "BCL2L1", "CASP3", "CASP8", "CASP9", "CYCS",
        "APAF1", "TP53", "BID", "BCL2L11", "BBC3", "FAS", "TNFRSF10A",
        "DIABLO", "XIAP", "MCL1", "BIRC5", "CDKN1A",
    ],
    "Cell cycle": [
        "CDK1", "CDK2", "CDK4", "CDK6", "CCNB1", "CCND1", "CCNE1", "CDKN1A",
        "CDKN1B", "CDKN2A", "E2F1", "RB1", "MYC", "AURKA", "AURKB", "PLK1",
        "BUB1", "MAD2L1", "CDC20", "TOP2A",
    ],
    "DNA repair": [
        "BRCA1", "BRCA2", "RAD51", "ATM", "ATR", "CHEK1", "CHEK2", "PARP1",
        "PARP2", "MLH1", "MSH2", "MSH6", "XRCC1", "OGG1", "ERCC1", "FEN1",
        "PCNA", "POLB", "LIG1", "TP53BP1",
    ],
    "PI3K-AKT-mTOR": [
        "PIK3CA", "PIK3CB", "PIK3R1", "AKT1", "AKT2", "MTOR", "PTEN",
        "RPTOR", "RICTOR", "TSC1", "TSC2", "RHEB", "PDPK1", "GSK3B",
        "FOXO1", "FOXO3", "RPS6KB1", "EIF4EBP1", "INPP4B", "AKT3",
    ],
    "MAPK signaling": [
        "KRAS", "NRAS", "HRAS", "BRAF", "RAF1", "MAP2K1", "MAP2K2", "MAPK1",
        "MAPK3", "MAPK8", "MAPK14", "DUSP1", "DUSP6", "SPRY2", "ETV4", "ETV5",
        "FOS", "JUN", "MYC", "ELK1",
    ],
    "Hypoxia": [
        "HIF1A", "EPAS1", "ARNT", "VEGFA", "SLC2A1", "LDHA", "PDK1", "BNIP3",
        "NDRG1", "CA9", "EGLN1", "EGLN3", "ANGPTL4", "ADM", "PGK1", "ENO1",
        "HK2", "MIF", "SERPINE1", "LOX",
    ],
    "p53 pathway": [
        "TP53", "MDM2", "MDM4", "CDKN1A", "GADD45A", "BBC3", "PMAIP1", "BAX",
        "ZMAT3", "RRM2B", "TIGAR", "SESN1", "SESN2", "TP53I3", "FDXR", "ATF3",
        "BTG2", "DDB2", "XPC", "PLK3",
    ],
    "Inflammation / NF-kB": [
        "NFKB1", "NFKB2", "RELA", "RELB", "IKBKB", "IKBKG", "NFKBIA", "TNF",
        "IL6", "IL1B", "CXCL8", "CCL2", "ICAM1", "VCAM1", "PTGS2", "NLRP3",
        "TLR4", "MYD88", "TRAF6", "STAT3",
    ],
    "Oxidative stress (NRF2)": [
        "NFE2L2", "KEAP1", "HMOX1", "NQO1", "GCLC", "GCLM", "TXNRD1", "TXN",
        "PRDX1", "SOD1", "SOD2", "CAT", "GPX1", "GSR", "SLC7A11", "FTL",
        "FTH1", "SRXN1", "G6PD", "PGD",
    ],
    "Cellular stress / UPR": [
        "HSPA1A", "HSPA1B", "HSPA5", "HSP90AA1", "DDIT3", "ATF3", "ATF4",
        "XBP1", "ERN1", "EIF2AK3", "JUN", "FOS", "HSPH1", "DNAJB1", "HSPB1",
        "CHAC1", "TRIB3", "ASNS", "SESN2", "SLC7A11",
    ],
    "EMT": [
        "CDH1", "CDH2", "VIM", "FN1", "SNAI1", "SNAI2", "TWIST1", "ZEB1",
        "ZEB2", "TGFB1", "TGFBR1", "SMAD2", "SMAD3", "MMP2", "MMP9", "ITGB1",
        "CTNNB1", "ACTA2", "COL1A1", "SPARC",
    ],
    "JAK-STAT": [
        "JAK1", "JAK2", "STAT1", "STAT2", "STAT3", "STAT5A", "STAT5B",
        "STAT6", "IFNGR1", "IFNAR1", "IRF1", "IRF9", "SOCS1", "SOCS3",
        "PTPN11", "IL6ST", "CSF2RB", "BIRC5", "MYC", "CCND1",
    ],
    "Metabolism": [
        "PKM", "HK2", "PFKL", "ALDOA", "GAPDH", "PGK1", "ENO1", "LDHA",
        "IDH1", "IDH2", "SDHA", "SDHB", "FH", "MDH2", "CS", "ACLY", "FASN",
        "ACACA", "SCD", "GLUD1",
    ],
    "Immune evasion": [
        "CD274", "PDCD1LG2", "HLA-A", "HLA-B", "B2M", "TAP1", "TAP2", "JAK1",
        "JAK2", "STAT1", "IDO1", "LGALS9", "CEACAM1", "CD47", "SIRPA",
        "TGFB1", "IL10", "VTCN1", "HAVCR2", "LAG3",
    ],
}

# Stress markers used as a crude viability / toxicity sanity check. A predicted
# response dominated by these genes may reflect broad cellular stress rather
# than a specific, disease-opposing mechanism.
STRESS_GENES = [
    "HSPA1A", "HSPA1B", "HSPA5", "HSPH1", "DNAJB1", "DDIT3", "ATF3", "ATF4",
    "TRIB3", "CHAC1", "ASNS",
]

PATHWAY_VERSION = "naturax-curated-v1 (subset, HGNC symbols)"


def pathway_for_gene(gene: str) -> list[str]:
    return [name for name, genes in PATHWAY_SETS.items() if gene in genes]


def all_pathway_genes() -> list[str]:
    seen: dict[str, None] = {}
    for genes in PATHWAY_SETS.values():
        for gene in genes:
            seen.setdefault(gene, None)
    return list(seen)
