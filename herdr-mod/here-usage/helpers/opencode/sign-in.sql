select json_extract(value, case json_extract(value, '$.type') when 'oauth' then '$.access' else '$.key' end)
  || '|' || coalesce(json_extract(value, '$.metadata.orgID'), '')
from (
  select value from credential where integration_id = 'opencode'
  order by active desc, time_created desc, id desc limit 1
)
where coalesce(json_extract(value, '$.metadata.server'), 'https://opencode.ai/console')
    in ('https://opencode.ai/console', 'https://console.opencode.ai')
  and (json_extract(value, '$.type') = 'key'
    or (json_extract(value, '$.type') = 'oauth'
      and (json_extract(value, '$.expires') = 0
        or json_extract(value, '$.expires') > cast(strftime('%s', 'now') as integer) * 1000 + 300000)));
