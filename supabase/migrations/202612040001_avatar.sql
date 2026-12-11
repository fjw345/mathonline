-- 用户头像：profiles 指向一条 media_assets 记录，读取时由后端输出
-- /api/v1/media/{id}。头像由服务端裁剪为 256×256 WebP，原图不落库。
-- 先执行本迁移，再部署包含头像上传接口的代码。
begin;

alter table public.profiles
  add column if not exists avatar_asset_id text;

alter table public.media_assets
  drop constraint if exists media_assets_purpose_check;

alter table public.media_assets
  add constraint media_assets_purpose_check
  check (purpose in ('question','answer','submission','solution','avatar'));

notify pgrst, 'reload schema';
commit;
