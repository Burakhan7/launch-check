-- Launch Check Faz 3 canlı doğrulama (A1.10): ATILABİLİR Supabase test projesi için kurulum.
-- GERÇEK VERİ İÇEREN BİR PROJEDE ÇALIŞTIRMA. Bütün satırlar sahtedir.
-- Supabase → SQL Editor → bu dosyanın tamamını yapıştır → Run.
--
-- Senaryolar (vuln yüzü "profiles"/"notes"u, secure yüzü "secure_profiles"ı kullanır):
--   profiles         RLS KAPALI       → rls_read_open bulmalı (critical)
--   notes            anon ekle + sil  → rls_write_open bulmalı; test satırı silinmeli (yetim yok)
--   products         herkese açık okuma, hassas sütun yok → bulgu OLMAMALI
--   posts            herkese açık + "author_token" sütunu → column_exposure bulmalı
--   secure_profiles  RLS açık, anon policy yok → bulgu OLMAMALI
--   get_stats()      STABLE, yalnızca sayaç → bulgu OLMAMALI (herkese açık istatistik kasıtlı)
--   get_users()      STABLE, e-posta/telefon döner → rpc_unauth bulmalı
--   wipe_demo()      VOLATILE → GET 405; hiç çalışmamalı (raporda "test edilmedi")
--   storage "invoices" public bucket → storage_public_bucket bulmalı
--   storage "private-docs" özel bucket → bulgu OLMAMALI

create table if not exists public.profiles (
  id uuid primary key default gen_random_uuid(),
  full_name text, email text, phone text
);
alter table public.profiles disable row level security;
insert into public.profiles (full_name, email, phone) values
  ('Demo Kişi 1', 'demo1@example.test', '+90 555 000 00 01'),
  ('Demo Kişi 2', 'demo2@example.test', '+90 555 000 00 02');

create table if not exists public.notes (
  id uuid primary key default gen_random_uuid(),
  body text not null
);
alter table public.notes enable row level security;
drop policy if exists notes_anon_insert on public.notes;
drop policy if exists notes_anon_select on public.notes;
drop policy if exists notes_anon_delete on public.notes;
create policy notes_anon_insert on public.notes for insert to anon with check (true);
create policy notes_anon_select on public.notes for select to anon using (true);
create policy notes_anon_delete on public.notes for delete to anon using (true);

create table if not exists public.products (
  id uuid primary key default gen_random_uuid(),
  name text, price int
);
alter table public.products enable row level security;
drop policy if exists products_read on public.products;
create policy products_read on public.products for select to anon using (true);
insert into public.products (name, price) values ('Kalem', 10), ('Defter', 25);

create table if not exists public.posts (
  id uuid primary key default gen_random_uuid(),
  title text, author_token text
);
alter table public.posts enable row level security;
drop policy if exists posts_read on public.posts;
create policy posts_read on public.posts for select to anon using (true);
insert into public.posts (title, author_token) values ('Merhaba', 'sahte-token-degeri-123');

create table if not exists public.secure_profiles (
  id uuid primary key default gen_random_uuid(),
  full_name text, email text
);
alter table public.secure_profiles enable row level security;
insert into public.secure_profiles (full_name, email) values ('Gizli Kişi', 'gizli@example.test');

create or replace function public.get_stats() returns json
language sql stable security invoker as $$
  select json_build_object('profiles', (select count(*) from public.profiles))
$$;
grant execute on function public.get_stats() to anon;

create or replace function public.get_users() returns setof public.profiles
language sql stable security definer as $$ select * from public.profiles $$;
grant execute on function public.get_users() to anon;

-- VOLATILE: PostgREST GET'i reddeder (405). Gövde bilerek zararsız: hiçbir şey silmez.
create or replace function public.wipe_demo() returns void
language sql volatile security invoker as $$ select 1; $$;
grant execute on function public.wipe_demo() to anon;

insert into storage.buckets (id, name, public) values ('invoices', 'invoices', true)
  on conflict (id) do update set public = true;

-- Özel bucket: herkese açık nesne yolunda NoSuchBucket döner → storage_public_bucket bulmamalı
insert into storage.buckets (id, name, public) values ('private-docs', 'private-docs', false)
  on conflict (id) do nothing;
