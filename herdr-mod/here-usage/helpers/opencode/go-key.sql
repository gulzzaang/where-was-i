select json_extract(value, '$.key') from (
  select value from credential where integration_id = 'opencode-go'
  order by active desc, time_created desc, id desc limit 1
) where json_extract(value, '$.type') = 'key';
