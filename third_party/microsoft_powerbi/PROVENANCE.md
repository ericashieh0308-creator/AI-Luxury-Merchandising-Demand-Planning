# Microsoft Power BI validation schemas

The Fabric JSON files are unmodified copies from Microsoft json-schemas commit
`1abf6c62414eb5e9acc5acd2a6a93ebf0ab19964`. They include the schemas used on the generated files and the referenced transitive resources. The registry registers both the published identifier and retrieval path because the embedded visual configuration schema identifies itself with a dot where its callers use a hyphen.

The compressed Report Theme schema is the unmodified `reportThemeSchema-2.142.json` from Microsoft Power BI Desktop Samples commit `bcc573acd49faeea262c1398e80a34e72d0f4679`. Decompression recovers the original file. Each repository's MIT license is included. The smaller schema versions match the generated PBIR preset and an observed native sample, independent of the latest schema version in the upstream repository.
