# VIGNAN MEGA MART — AI-Powered Smart Store Locator

> **Fictional academic demo.** The store, its layout, products, prices and stock are invented
> for a college project. Real brand names are used only to make the demo data realistic.

Workflow (from the project PPT): **Scan QR → Open website → Search product → See aisle, shelf & side → Request staff help**

## Architecture

```
Customer phone ──QR──▶ React + TS + Tailwind site ──┐
                                                    ├──▶ Supabase (PostgreSQL + Auth + Realtime)
Staff browser  ─────▶ /staff dashboard (login)  ────┘
```

| Layer | Choice | Why |
|---|---|---|
| Frontend | React + TypeScript + Tailwind, built with Vite | Matches your spec |
| Backend | Supabase | Gives PostgreSQL, login, and live updates without writing a server |
| Security | Row Level Security (RLS) | Customers can only read products and *create* requests; only logged-in staff can edit |
| Secrets | Only the public `anon` key goes in the frontend `.env` | Never put the `service_role` key in frontend code |

## Store layout (generated)
12 departments → 46 categories → 27 aisles → 324 shelf positions (6 shelves × Left/Right per aisle).
Every product points to exactly one shelf, so every product has a valid location.

## Build stages
- [x] **Stage 1 — Data foundation:** schema, security policies, 1,000+ product seed, verification
- [ ] Stage 2 — Project setup + customer search (autocomplete, product card, location)
- [ ] Stage 3 — Floor map, filters, request assistance, recent searches, QR page
- [ ] Stage 4 — Staff login, dashboard, product CRUD, CSV import/export
- [ ] Stage 5 — Request queue, low-stock alerts, analytics charts
- [ ] Stage 6 — Testing checklist + deployment (Vercel)

## Stage 1: set up the database (≈10 minutes)

1. Create a free account at https://supabase.com and click **New project**. Save the database password.
2. Open **SQL Editor → New query**, paste all of `supabase/migrations/001_schema.sql`, click **Run**.
3. New query again, paste all of `supabase/seed.sql`, click **Run** (about 2,700 lines; it may take a few seconds).
4. **Verify the real count.** Run:
   ```sql
   select count(*) as products, count(distinct name) as unique_names, count(distinct barcode) as unique_barcodes from products;
   select count(*) from products p left join shelves s on s.id = p.shelf_id where s.id is null;  -- must be 0
   ```
   Expected: `2247 | 2247 | 2247`, and `0`.
5. Create your first staff login: **Authentication → Users → Add user** (email + password, tick *Auto confirm*).
   Then run (replace the email):
   ```sql
   insert into staff_users (user_id, full_name, role)
   select id, 'Your Name', 'admin' from auth.users where email = 'you@example.com';
   ```

## Regenerating the data
`python3 scripts/generate_seed.py` rebuilds `database/seed/products.csv`, `supabase/seed.sql`
and a throw-away `verify.sqlite`. The output is deterministic (fixed random seed).
`products.csv` has the same columns the staff CSV import will use in Stage 4.

## Known limitations (honest status)
- **Product images:** `image_url` is empty for all products. I have no internet access in my build
  environment, so I could not download real photos. The website will show a clean category-coloured
  placeholder until you upload images (Supabase Storage) or fill `image_url`. Use only images you have rights to.
- **Schema not executed by me:** my environment has no PostgreSQL, so I validated the data with SQLite
  (counts, uniqueness, foreign keys) but the Postgres schema and RLS policies are untested until you run step 2–3.
