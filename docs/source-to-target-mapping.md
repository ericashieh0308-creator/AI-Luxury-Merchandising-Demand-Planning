# Source-to-target mapping

| Source field | Target and rule |
|---|---|
| Fashion Transaction Date | retail_sale.day; configured date formats; ambiguous parses rejected |
| Sales Type | sales_type.code and classification; mapping lists in ingestion TOML |
| Is Return; Reason of Return | retail_sale.is_return and return_reason; configured true/false vocabulary |
| Product No; Description | Model SKU and description; no numeric coercion; bracketed or explicitly tagged description identifiers are consistency signals |
| Product Division, Category, Subcategory, Segment | retailer_product hierarchy attributes; log incompatible first-seen attributes |
| Store; Store Type | retailer_store with type supplied by inventory; most specific nonblank available attribute |
| Supplier; Sales Channel | Supplier/channel code dimensions; fact-level references |
| Qty Sold; Sales Amount; Cogs | retail_sale raw totals; normalized signed fields require the configured convention and consistent signs |
| Number of Transactions | Reported aggregate count, separate from records, units and return records |
| Start Date; End Date; Stock Status | Stock source start/end plus clipped end-exclusive and status dimension |
| Qty on hand; Stocks Selling Amount; Cost of Stocks | Snapshot quantity and source valuations; value consistency checked alongside quantities |
| Stock Unit Selling Price; Stock Unit Cost Price | Scaled exact unit valuation used in checks |
| Cosmetics event_time, event_type, product_id | UTC event timestamp, known event type and independent nullable beauty SKU |
| Cosmetics brand, category_code, category_id, price | Optional beauty metadata, observed price value without currency confirmation |
| Cosmetics user_id and user_session | Dropped at the normalization boundary. Excluded from facts, hashes, exceptions and aggregates. |

All expected Fashion headers are declared beside the parser. Mapped original Fashion text is retained locally for accepted rows. Unmapped columns are ignored, rejected rows can be found in the immutable original by logical CSV record number, and no duplicate is silently removed. The per-file reconciliation compares accepted numeric source values to SQLite, with rejected rows accounted for separately.
