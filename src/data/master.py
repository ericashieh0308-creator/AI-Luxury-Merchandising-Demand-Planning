"""Conservative first-seen master attributes with explicit conflicts."""

import re

EMBEDDED_ID = re.compile(r"^\s*\[([^\]]+)\]|\b(?:SKU|Product No)\s*[:#]\s*([\w.-]+)", re.IGNORECASE)


def member(connection, table: str, key: str, attrs: dict, issue):
    columns = tuple(attrs)
    if not columns:
        connection.execute(f"INSERT OR IGNORE INTO {table} VALUES (?)", (key,))
        return
    placeholders = ", ".join("?" for _ in range(len(columns) + 1))
    cursor = connection.execute(
        f"INSERT OR IGNORE INTO {table} VALUES ({placeholders})", (key, *attrs.values())
    )
    if cursor.rowcount:
        return
    previous = connection.execute(
        f"SELECT {', '.join(columns)} FROM {table} WHERE rowid = "
        f"(SELECT rowid FROM {table} WHERE {KEYS[table]} = ?)", (key,)
    ).fetchone()
    for name, old in zip(columns, previous, strict=True):
        value = attrs[name]
        if old is not None and value is not None and old != value:
            issue(f"master_conflict_{table}_{name}", "HIGH")
        elif old is None and value is not None:
            connection.execute(f"UPDATE {table} SET {name} = ? WHERE {KEYS[table]} = ?", (value, key))


class MasterCache:
    """Skip repeated database lookups for the same conflict-free attributes."""

    def __init__(self, connection):
        self.connection = connection
        self.confirmed = {}

    def member(self, table, key, attrs, issue):
        identity = (table, key)
        if self.confirmed.get(identity) == attrs:
            return
        conflict = False

        def record(code, severity):
            nonlocal conflict
            conflict = True
            issue(code, severity)

        member(self.connection, table, key, attrs, record)
        if conflict:
            self.confirmed.pop(identity, None)
        else:
            if len(self.confirmed) >= 32_768:
                self.confirmed.clear()
            self.confirmed[identity] = attrs


KEYS = {"retailer_product": "sku", "retailer_store": "code", "beauty_product": "sku", "sales_type": "code"}
KEYS.update({"extended_product": "sku", "extended_store": "store"})


def retailer_dimensions(connection, row: dict, issue):
    description = row["description"]
    embedded = EMBEDDED_ID.search(description)
    if embedded and next(value for value in embedded.groups() if value) != row["sku"]:
        issue("embedded_product_identifier_conflict", "HIGH")
    member(connection, "retailer_product", row["sku"], {
        field: row[field] or None for field in ("description", "division", "category", "subcategory", "segment")
    }, issue)
    member(connection, "retailer_store", row["store"], {"store_type": row.get("store_type") or None}, issue)
    member(connection, "retailer_supplier", row["supplier"], {}, issue)
    member(connection, "retailer_channel", row["channel"], {}, issue)
