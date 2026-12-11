-- VIGNAN MEGA MART - database schema (PostgreSQL / Supabase)
-- Fictional academic demo. Run this FIRST, then supabase/seed.sql.

create extension if not exists pg_trgm;

-- ------------------------------------------------------------ store layout
create table store_info (
  id            int primary key check (id = 1),          -- single-row table
  name          text not null,
  tagline       text,
  address       text,
  phone         text,
  opening_hours text
);

create table departments (
  id   int primary key,
  name text not null unique
);

create table categories (            -- a "category" here is a subcategory inside a department
  id            int primary key,
  department_id int  not null references departments(id) on delete restrict,
  name          text not null,
  unique (department_id, name)
);

create table aisles (
  aisle_number  int primary key check (aisle_number > 0),
  department_id int not null references departments(id) on delete restrict
);

create table shelves (
  id            serial primary key,
  aisle_number  int  not null references aisles(aisle_number) on delete cascade,
  shelf_number  int  not null check (shelf_number between 1 and 6),
  side          text not null check (side in ('Left', 'Right')),
  unique (aisle_number, shelf_number, side)
);

-- ------------------------------------------------------------ products
create table products (
  id             serial primary key,
  product_code   text    not null unique,                    -- e.g. VMM-00001
  barcode        text    not null unique check (barcode ~ '^[0-9]{8,14}$'),
  name           text    not null unique check (length(trim(name)) > 1),
  brand          text    not null,
  category_id    int     not null references categories(id) on delete restrict,
  image_url      text,
  mrp            numeric(10,2) not null check (mrp > 0),
  selling_price  numeric(10,2) not null check (selling_price > 0),
  stock_quantity int     not null default 0 check (stock_quantity >= 0),
  low_stock_threshold int not null default 10 check (low_stock_threshold >= 0),
  shelf_id       int     not null references shelves(id) on delete restrict,   -- every product MUST have a location
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint selling_not_above_mrp check (selling_price <= mrp),
  -- values the customer site and dashboard can rely on, always computed by the database:
  discount_percent numeric(5,2) generated always as (round((mrp - selling_price) * 100 / mrp, 2)) stored,
  availability text generated always as (
      case when stock_quantity = 0 then 'Out of Stock'
           when stock_quantity <= low_stock_threshold then 'Low Stock'
           else 'In Stock' end) stored
);
create index products_name_trgm   on products using gin (name  gin_trgm_ops);
create index products_brand_trgm  on products using gin (brand gin_trgm_ops);
create index products_category    on products (category_id);
create index products_shelf       on products (shelf_id);

create or replace function touch_updated_at() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;
create trigger products_touch before update on products
  for each row execute function touch_updated_at();

-- ------------------------------------------------------------ staff
-- One row per staff login. The login itself lives in Supabase Auth (auth.users).
create table staff_users (
  user_id    uuid primary key references auth.users(id) on delete cascade,
  full_name  text not null,
  role       text not null default 'staff' check (role in ('staff', 'admin')),
  created_at timestamptz not null default now()
);

create or replace function is_staff() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from staff_users where user_id = auth.uid());
$$;

-- ------------------------------------------------------------ customer activity
create table assistance_requests (
  id            bigserial primary key,
  product_id    int references products(id) on delete set null,
  product_name  text,                                   -- snapshot, kept if the product is deleted later
  customer_note text check (length(customer_note) <= 300),
  customer_location text check (length(customer_location) <= 100),  -- e.g. "Near Aisle 4"
  status        text not null default 'Pending'
                check (status in ('Pending', 'Accepted', 'In Progress', 'Completed')),
  handled_by    uuid references staff_users(user_id) on delete set null,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index assist_status on assistance_requests (status, created_at desc);
create trigger assist_touch before update on assistance_requests
  for each row execute function touch_updated_at();

create table search_history (
  id          bigserial primary key,
  query       text not null check (length(trim(query)) between 1 and 80),
  result_count int not null default 0,
  product_id  int references products(id) on delete set null,   -- set when the customer opens a result
  created_at  timestamptz not null default now()
);
create index search_history_time  on search_history (created_at desc);
create index search_history_query on search_history (lower(query));

-- ------------------------------------------------------------ row level security
alter table store_info           enable row level security;
alter table departments          enable row level security;
alter table categories           enable row level security;
alter table aisles               enable row level security;
alter table shelves              enable row level security;
alter table products             enable row level security;
alter table staff_users          enable row level security;
alter table assistance_requests  enable row level security;
alter table search_history       enable row level security;

-- public (customers, no login): read-only store data
create policy "public read store_info"  on store_info  for select using (true);
create policy "public read departments" on departments for select using (true);
create policy "public read categories"  on categories  for select using (true);
create policy "public read aisles"      on aisles      for select using (true);
create policy "public read shelves"     on shelves     for select using (true);
create policy "public read products"    on products    for select using (true);

-- staff: full control of catalogue and layout
create policy "staff write store_info"  on store_info  for all using (is_staff()) with check (is_staff());
create policy "staff write departments" on departments for all using (is_staff()) with check (is_staff());
create policy "staff write categories"  on categories  for all using (is_staff()) with check (is_staff());
create policy "staff write aisles"      on aisles      for all using (is_staff()) with check (is_staff());
create policy "staff write shelves"     on shelves     for all using (is_staff()) with check (is_staff());
create policy "staff write products"    on products    for all using (is_staff()) with check (is_staff());

-- staff can see the staff list; nobody can edit it from the browser (add staff in the SQL editor)
create policy "staff read staff_users"  on staff_users for select using (is_staff());

-- assistance requests: customers may only CREATE a Pending request; only staff can read / update
create policy "anyone create request" on assistance_requests for insert
  with check (status = 'Pending' and handled_by is null);
create policy "staff read requests"   on assistance_requests for select using (is_staff());
create policy "staff update requests" on assistance_requests for update using (is_staff()) with check (is_staff());
create policy "staff delete requests" on assistance_requests for delete using (is_staff());

-- search history: customers may only add rows; only staff can read the analytics
create policy "anyone log search" on search_history for insert with check (true);
create policy "staff read searches" on search_history for select using (is_staff());

-- ------------------------------------------------------------ helper functions (called from the website)
-- Customer search: name, brand or category, ranked by similarity. Returns location in one query.
create or replace function search_products(q text, max_rows int default 30)
returns table (id int, product_code text, name text, brand text, category text, department text,
               image_url text, mrp numeric, selling_price numeric, discount_percent numeric,
               stock_quantity int, availability text, aisle_number int, shelf_number int, side text)
language sql stable as $$
  select p.id, p.product_code, p.name, p.brand, c.name, d.name, p.image_url, p.mrp, p.selling_price,
         p.discount_percent, p.stock_quantity, p.availability, s.aisle_number, s.shelf_number, s.side
  from products p
  join categories c  on c.id = p.category_id
  join departments d on d.id = c.department_id
  join shelves s     on s.id = p.shelf_id
  where p.name ilike '%' || q || '%' or p.brand ilike '%' || q || '%'
        or c.name ilike '%' || q || '%' or d.name ilike '%' || q || '%'
        or similarity(p.name, q) > 0.25
  order by (p.name ilike q || '%') desc, (p.availability <> 'Out of Stock') desc,
           similarity(p.name, q) desc, p.name
  limit least(max_rows, 100);
$$;

-- Analytics for the staff dashboard (RLS on search_history still applies: staff only)
create or replace view top_searches as
  select lower(query) as query, count(*) as searches, max(created_at) as last_searched
  from search_history group by lower(query) order by searches desc;
alter view top_searches set (security_invoker = true);

create or replace view zero_result_searches as
  select lower(query) as query, count(*) as searches
  from search_history where result_count = 0 group by lower(query) order by searches desc;
alter view zero_result_searches set (security_invoker = true);

-- Realtime: lets the staff dashboard see new requests instantly, and customers see staff changes
alter publication supabase_realtime add table products;
alter publication supabase_realtime add table assistance_requests;
