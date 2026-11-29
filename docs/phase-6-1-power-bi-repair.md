# Phase 6.1 Power BI Desktop repair

## Root cause and corrections

The previous generator omitted `Report/definition/version.json`. Its validator only checked a subset of the report tree, so the missing required PBIR metadata escaped validation. Validation against Microsoft's published schemas also exposed a missing `layoutOptimization` property in `report.json`.

The corrected project declares PBIP 1.0, the report and TMDL semantic-model envelopes at 4.0, and the enhanced report definition at 2.0.0. The report, page, navigation, and visual schema versions are pinned to the same combination observed in the ShelfMart Desktop export. The generator adds the official schema declarations for all three envelopes. It uses the built-in Power BI base theme and an independently schema-validated local custom theme package. The model editor settings disable automatic type detection and automatic relationship import or refresh. Power Query converts blank CSV cells to null before applying types. The local validation copy points to its own data directory and preserves the portable source project.

Validation now checks mandatory files, compatible version values, visual bindings and role properties, theme registration and files, model and report references, typed CSVs, key cardinality, fact grain, approved DAX expressions, and the exact supported TMDL templates. Unexpected model properties and variation definitions fail static validation. The repair preserves all 12 pages and 16 measures, including the Ivory and Champagne design, separated observed data, and existing KPI definitions.

## Official materials and evidence boundary

Microsoft's published PBIP, PBIR, PBISM, editor settings, version, report, page metadata, page, and visual JSON schemas were obtained from the Microsoft json-schemas repository. The Microsoft Power BI Desktop Samples theme schema is also bundled. All references required by these schemas are resolved offline. The included MIT license files and provenance file identify the upstream commits. The Microsoft Fabric Git-integration documentation was available through its MicrosoftDocs repository. The cloud proxy denied the Microsoft Learn PBIP, PBIR, and TMDL pages and the developer.microsoft.com schema endpoint directly. Their JSON schema files were recovered from the official Microsoft GitHub repositories. The Microsoft semantic-model definition specification states that TMDL content has no JSON schema. TMDL checks here are static template and reference checks, with no TOM deserialization or Desktop execution.

- [Microsoft Fabric Git integration source format](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/cicd/git-integration/source-code-format.md)
- [Microsoft Power BI report definition schemas](https://github.com/microsoft/json-schemas/tree/1abf6c62414eb5e9acc5acd2a6a93ebf0ab19964/fabric/item/report)
- [Microsoft semantic model definition structure](https://github.com/microsoft/json-schemas/blob/1abf6c62414eb5e9acc5acd2a6a93ebf0ab19964/fabric/item/semanticModel/definitionStructure/1.0.0/definitionStructure.json)
- [Microsoft theme schemas](https://github.com/microsoft/powerbi-desktop-samples/tree/bcc573acd49faeea262c1398e80a34e72d0f4679/Report%20Theme%20JSON%20Schema)
- [ShelfMart exported PBIP reference](https://github.com/pbiplint/pbiplint/tree/23965b72a42bc8e53a5822b7997d4540be5c1258/tests/fixtures/shelfmart)

## Run the Power BI-only repair on Windows

Run from the repository root in PowerShell. The repair uses the approved synthetic Phase 6 bundle and a hash-verified existing private Phase 6 extract when available. It can also use an existing private planning presentation extract. It writes a versioned portable package under `output/powerbi-repair` and a fresh local validation copy under `output/powerbi-local`. The existing Excel, Streamlit, report, and source artifacts remain in their original locations. The repair does not reingest, train, or optimize.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain | Where-Object { $_ -ne '?? config/integration.local.toml' })) { throw 'Use the development branch and resolve other local changes first.' }; git fetch origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }; git merge --ff-only --no-overwrite-ignore FETCH_HEAD; if ($LASTEXITCODE -ne 0) { throw 'Fast-forward update failed. Local files were preserved.' }; .\\scripts\\repair_powerbi.ps1
```

Power BI Desktop receives the configured public PBIP through the Windows file association. Select **Refresh** and confirm all pages load. Compare the headline cards with the Phase 6 KPI reconciliation and review slicers and formatting. Desktop opening, refresh, rendering, and DAX execution require local native confirmation. CI uses the repair's static mode.
