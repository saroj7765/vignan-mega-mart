#!/usr/bin/env python3
"""
Generates the VIGNAN MEGA MART demo data.

Outputs
  database/seed/products.csv          - all products (also usable for the CSV import feature)
  supabase/seed.sql                   - INSERT statements for Postgres / Supabase
  database/seed/verify.sqlite         - throw-away SQLite copy used ONLY to verify the data

Run:  python3 scripts/generate_seed.py
"""
import csv, math, os, random, sqlite3, hashlib
from catalog_data import DEPARTMENTS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHELVES_PER_AISLE = 6          # shelf numbers 1..6
SIDES = ["Left", "Right"]
SLOTS_PER_AISLE = SHELVES_PER_AISLE * len(SIDES)   # 12 shelf positions per aisle
MAX_PER_SLOT = 10              # soft limit of products per shelf position
rnd = random.Random(2026)      # fixed seed -> same data every run


def h(text, mod):  # deterministic hash -> int
    return int(hashlib.md5(text.encode()).hexdigest(), 16) % mod


def ean13(n):
    """Valid EAN-13 barcode. 890 = India GS1 prefix, 1234 = fictional company block."""
    body = f"8901234{n:05d}"
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - s % 10) % 10)


# ---------------------------------------------------------------- 1. build products
products = []   # dicts
for d_idx, (dept, subcats) in enumerate(DEPARTMENTS, start=1):
    for sub in subcats:
        for brand, items in sub["lines"]:
            for item in items:
                pname, price = item.rsplit("@", 1)
                price = float(price)
                for size, mult in sub["sizes"]:
                    name = pname if pname.startswith(brand) else f"{brand} {pname}"
                    if len(sub["sizes"]) > 1 or size != "Standard":
                        name += f" ({size})"
                    mrp = max(5, round(price * mult))
                    fresh = dept == "Fruits & Vegetables"
                    disc = 0 if fresh and h(name, 3) else [0, 0, 5, 5, 8, 10, 10, 12, 15, 18, 20][h(name, 11)]
                    if brand in ("Parle", "Maggi") and mrp <= 20:
                        disc = 0
                    selling = max(1, round(mrp * (1 - disc / 100)))
                    roll = rnd.random()
                    stock = 0 if roll < 0.05 else rnd.randint(1, 9) if roll < 0.13 else rnd.randint(15, 220)
                    products.append(dict(dept=dept, sub=sub["name"], brand=brand, name=name,
                                         mrp=mrp, selling=selling, stock=stock))

# ---------------------------------------------------------------- 2. allocate store layout
# Each subcategory gets consecutive shelf positions inside its department. Aisles are
# numbered continuously through the store, department after department.
by_sub = {}
for p in products:
    by_sub.setdefault((p["dept"], p["sub"]), []).append(p)

aisles = []      # (aisle_no, department)
shelves = []     # (shelf_id, aisle_no, shelf_no, side)
next_aisle = 1
dept_rows = []
cat_rows = []
for d_idx, (dept, subcats) in enumerate(DEPARTMENTS, start=1):
    dept_rows.append((d_idx, dept))
    slots_needed = []
    for sub in subcats:
        n = len(by_sub[(dept, sub["name"])])
        slots_needed.append(max(1, math.ceil(n / MAX_PER_SLOT)))
    total_slots = sum(slots_needed)
    n_aisles = math.ceil(total_slots / SLOTS_PER_AISLE)
    dept_aisles = list(range(next_aisle, next_aisle + n_aisles))
    next_aisle += n_aisles
    for a in dept_aisles:
        aisles.append((a, d_idx))
    # slot order: aisle -> shelf -> side, so neighbouring products sit across from each other
    slot_list = [(a, s, side) for a in dept_aisles for s in range(1, SHELVES_PER_AISLE + 1) for side in SIDES]
    cursor = 0
    for sub, ns in zip(subcats, slots_needed):
        cat_rows.append((len(cat_rows) + 1, d_idx, sub["name"]))
        items = sorted(by_sub[(dept, sub["name"])], key=lambda p: (p["brand"], p["name"]))
        per = math.ceil(len(items) / ns)
        for i, p in enumerate(items):
            a, s, side = slot_list[cursor + min(i // per, ns - 1)]
            p["aisle"], p["shelf"], p["side"] = a, s, side
        cursor += ns

# shelf table: every aisle x 6 shelves x 2 sides
shelf_id = {}
for a, _ in aisles:
    for s in range(1, SHELVES_PER_AISLE + 1):
        for side in SIDES:
            sid = len(shelf_id) + 1
            shelf_id[(a, s, side)] = sid
            shelves.append((sid, a, s, side))

cat_id = {(dept_rows[di - 1][1], name): cid for cid, di, name in cat_rows}
dept_id = {name: i for i, name in dept_rows}

# ---------------------------------------------------------------- 3. finalize ids
products.sort(key=lambda p: (dept_id[p["dept"]], p["sub"], p["brand"], p["name"]))
for i, p in enumerate(products, start=1):
    p["id"] = i
    p["code"] = f"VMM-{i:05d}"
    p["barcode"] = ean13(i)
    p["category_id"] = cat_id[(p["dept"], p["sub"])]
    p["shelf_id"] = shelf_id[(p["aisle"], p["shelf"], p["side"])]
    p["discount"] = round((p["mrp"] - p["selling"]) * 100 / p["mrp"], 2)
    p["status"] = "Out of Stock" if p["stock"] == 0 else "Low Stock" if p["stock"] <= 10 else "In Stock"

# ---------------------------------------------------------------- 4. CSV
os.makedirs(f"{ROOT}/database/seed", exist_ok=True)
CSV_COLS = ["product_code", "barcode", "name", "brand", "department", "category",
            "mrp", "selling_price", "stock_quantity", "aisle_number", "shelf_number", "side", "image_url"]
with open(f"{ROOT}/database/seed/products.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(CSV_COLS)
    for p in products:
        w.writerow([p["code"], p["barcode"], p["name"], p["brand"], p["dept"], p["sub"],
                    p["mrp"], p["selling"], p["stock"], p["aisle"], p["shelf"], p["side"], ""])


# ---------------------------------------------------------------- 5. Postgres seed.sql
def q(s):
    return "'" + str(s).replace("'", "''") + "'"


out = ["-- VIGNAN MEGA MART demo seed (fictional academic data). Generated by scripts/generate_seed.py",
       "-- Run AFTER supabase/migrations/001_schema.sql", "begin;", ""]
out.append("insert into store_info (id, name, tagline, address, phone, opening_hours) values "
           "(1, 'VIGNAN MEGA MART', 'Find the aisle. Keep shopping.', "
           "'Fictional demo store - academic project', '000-000-0000', '08:00 - 22:00');")
out.append("insert into departments (id, name) values\n" + ",\n".join(f"({i}, {q(n)})" for i, n in dept_rows) + ";")
out.append("insert into categories (id, department_id, name) values\n" +
           ",\n".join(f"({c}, {d}, {q(n)})" for c, d, n in cat_rows) + ";")
out.append("insert into aisles (aisle_number, department_id) values\n" +
           ",\n".join(f"({a}, {d})" for a, d in aisles) + ";")
out.append("insert into shelves (id, aisle_number, shelf_number, side) values\n" +
           ",\n".join(f"({i}, {a}, {s}, {q(side)})" for i, a, s, side in shelves) + ";")
rows = [f"({p['id']}, {q(p['code'])}, {q(p['barcode'])}, {q(p['name'])}, {q(p['brand'])}, {p['category_id']}, "
        f"{p['mrp']}, {p['selling']}, {p['stock']}, {p['shelf_id']})" for p in products]
for i in range(0, len(rows), 250):
    out.append("insert into products (id, product_code, barcode, name, brand, category_id, mrp, selling_price, "
               "stock_quantity, shelf_id) values\n" + ",\n".join(rows[i:i + 250]) + ";")
out.append("select setval(pg_get_serial_sequence('products','id'), (select max(id) from products));")
out.append("select setval(pg_get_serial_sequence('shelves','id'), (select max(id) from shelves));")
out.append("commit;")
os.makedirs(f"{ROOT}/supabase", exist_ok=True)
with open(f"{ROOT}/supabase/seed.sql", "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")

# ---------------------------------------------------------------- 6. SQLite verification copy
vp = f"{ROOT}/database/seed/verify.sqlite"
if os.path.exists(vp):
    os.remove(vp)
con = sqlite3.connect(vp)
con.executescript("""
create table departments(id integer primary key, name text unique not null);
create table categories(id integer primary key, department_id int not null references departments(id), name text not null);
create table aisles(aisle_number integer primary key, department_id int not null references departments(id));
create table shelves(id integer primary key, aisle_number int not null references aisles(aisle_number),
                     shelf_number int not null, side text not null check(side in ('Left','Right')),
                     unique(aisle_number, shelf_number, side));
create table products(id integer primary key, product_code text unique not null, barcode text unique not null,
                      name text unique not null, brand text not null, category_id int not null references categories(id),
                      mrp real not null, selling_price real not null, stock_quantity int not null check(stock_quantity>=0),
                      shelf_id int not null references shelves(id), check(selling_price<=mrp));
""")
con.executemany("insert into departments values (?,?)", dept_rows)
con.executemany("insert into categories values (?,?,?)", cat_rows)
con.executemany("insert into aisles values (?,?)", aisles)
con.executemany("insert into shelves values (?,?,?,?)", shelves)
con.executemany("insert into products values (?,?,?,?,?,?,?,?,?,?)",
                [(p["id"], p["code"], p["barcode"], p["name"], p["brand"], p["category_id"],
                  p["mrp"], p["selling"], p["stock"], p["shelf_id"]) for p in products])
con.commit()
con.close()
print(f"Generated {len(products)} products, {len(cat_rows)} categories, {len(aisles)} aisles, {len(shelves)} shelves")
