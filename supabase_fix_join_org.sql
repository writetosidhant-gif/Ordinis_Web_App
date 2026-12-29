-- Fix: column reference "id" is ambiguous in join_organization.
-- Run this in the Supabase SQL editor. It replaces only the join function.

create or replace function public.join_organization(p_join_code text)
returns table (id bigint, name text, role text, admin_emails text[], data jsonb)
language plpgsql
security definer
set search_path = public
as $$
declare
  org public.organizations%rowtype;
  member_role text;
  user_email text;
  user_name text;
begin
  if auth.uid() is null then
    raise exception 'Sign in before joining an organization.';
  end if;

  select *
    into org
  from public.organizations
  where join_code_hash = public.hash_join_code(p_join_code);

  if not found then
    raise exception 'That organization code is not valid.';
  end if;

  select lower(email), coalesce(raw_user_meta_data->>'name', split_part(email, '@', 1))
    into user_email, user_name
  from auth.users
  where auth.users.id = auth.uid();

  insert into public.users (id, name, email)
  values (auth.uid(), user_name, user_email)
  on conflict on constraint users_pkey do update
    set email = excluded.email,
        name = coalesce(nullif(public.users.name, ''), excluded.name),
        updated_at = timezone('utc'::text, now());

  member_role := case
    when user_email = any (org.admin_emails) then 'admin'
    else 'member'
  end;

  insert into public.organization_members (user_id, organization_id, role)
  values (auth.uid(), org.id, member_role)
  on conflict (user_id, organization_id) do update
    set role = excluded.role;

  return query
    select org.id, org.name, member_role, org.admin_emails, org.data;
end;
$$;

grant execute on function public.join_organization(text) to authenticated;
