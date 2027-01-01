-- KEYS[1] = state key
--
-- ARGV[1] = expected revision
-- ARGV[2] = new revision
-- ARGV[3] = serialized value
--
-- Return:
--   {0}             missing
--   {-1}            conflict
--   {1, expires_at} success

local key = KEYS[1]

local revision = redis.call("HGET", key, "revision")

if not revision then
    return {0}
end

if revision ~= ARGV[1] then
    return {-1}
end

local expires_at = redis.call("HGET", key, "expires_at") or ""

redis.call("HSET", key, "revision", ARGV[2], "value", ARGV[3])

return {1, expires_at}
