-- Cho phép nhiều kênh khác nhau có thể theo dõi nhiều nguồn Group/Page độc lập
-- (Chống trùng theo cặp (id_tiktok, source_url) thay vì khóa cứng toàn cục trên source_url).

alter table if exists public.facebook_group_sources
    drop constraint if exists facebook_group_sources_source_url_key;

create unique index if not exists facebook_group_sources_channel_url_unique
    on public.facebook_group_sources (id_tiktok, source_url);

drop index if exists public.facebook_sources_active_url_unique;

create unique index if not exists facebook_sources_channel_active_url_unique
    on public.facebook_sources (id_tiktok, source_url)
    where is_active = true;
